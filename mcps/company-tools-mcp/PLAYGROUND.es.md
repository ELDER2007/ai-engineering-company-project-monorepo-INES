# Probar el servidor con MCP Playground

_English version: [PLAYGROUND.md](./PLAYGROUND.md)._

**Estado: probado en [MCP Playground](https://www.mcpplayground.tech/connect) el 2026-12-04**, con Auth0 (plan gratuito) como proveedor OAuth, datos de demo y
la dirección pública reenviada de Codespaces. Lo que mostró está al final.

## Antes de empezar

- MCP Playground se conecta desde **sus propios servidores**, así que `localhost` no sirve, y el token que pegues pasa por un tercero: usa **solo datos de demo**,
  un token de corta duración, y apágalo todo al terminar.
- En tu proveedor OAuth:
  1. una **API / recurso** cuyo identificador sea exactamente la dirección pública del servidor, `https://<nombre-del-codespace>-8900.app.github.dev/mcp`;
  2. dentro, los permisos `incidents:read`, `incidents:write`, `inventory:read`;
  3. una aplicación **machine-to-machine** autorizada a usarlos. Su secreto no va al repositorio ni a ningún chat.

Con **Auth0**: la API está en *Applications → APIs* (identificador = la dirección pública, algoritmo `RS256`); la aplicación es *Machine to Machine* con los tres
permisos en *Client Access*; el emisor es `https://<tu dominio>/`; y en *Credentials* el método *Client Secret (Basic)*. Auth0 rechaza el parámetro `resource` al
pedir un token, así que el comando de abajo repite la petición solo con `audience`. La página de precios de Logto (2026-12-04) no incluía recursos de API ni
permisos en su plan gratuito.

## Pasos

1. Arranca la API de la empresa con datos de demo (nunca la base de datos real):

   ```bash
   cd services/api
   DATABASE_URL= TELEMETRY_DATABASE_URL= REPORTING_DATABASE_URL= DATA_DIR=$HOME/mcp-demo \
   AUTH_INITIAL_EMAIL=mcp-server@example.com AUTH_INITIAL_PASSWORD=<elige una> uv run uvicorn main:app --port 8000
   ```

2. En otra terminal, arranca el servidor MCP:

   ```bash
   cd mcps/company-tools-mcp
   export MCP_AUTH_ISSUER=<emisor de tu proveedor>
   export MCP_RESOURCE_URL=https://$CODESPACE_NAME-8900.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN/mcp
   export NEXOVA_API_EMAIL=mcp-server@example.com NEXOVA_API_PASSWORD=<la misma>
   uv run python -m company_tools_mcp
   ```

3. En la pestaña **Ports** de Codespaces, puerto `8900` → clic derecho → *Port Visibility* → **Public**. Vuelve a privado cada vez que se arranca de nuevo el servidor.
4. En una tercera terminal, pide un token (el secreto se pide sin mostrarlo):

   ```bash
   cd mcps/company-tools-mcp
   MCP_AUTH_ISSUER=<emisor> MCP_RESOURCE_URL=<la misma dirección> MCP_CLIENT_ID=<id de la aplicación> uv run python -m company_tools_mcp.get_token
   ```

5. En [Connect](https://www.mcpplayground.tech/connect): la dirección terminada en `/mcp`, y en el panel de cabeceras de autenticación la cabecera `Authorization`
   con el valor `Bearer <token>`. Conecta y abre el Playground.
6. Al terminar: el puerto vuelve a **Private** y se paran los dos servidores.

## Un flujo completo por cada herramienta

| # | Herramienta | Argumentos | Esperado |
| --- | --- | --- | --- |
| 0 | (conectar **sin** la cabecera) | | Rechazado: `401`, `missing_auth_header` |
| 1 | `create_incident` | `title`: `Prueba desde Playground`, `description`: `Ticket de demo`, `category`: `TECHNICAL`, `origin`: `internal`, `branch`: `central` | Un ticket nuevo, `status: open`. Apunta su `id` |
| 2 | `get_incident` | `incident_id`: ese id | El mismo ticket, con `allowed_transitions` |
| 3 | `list_incidents` | `status`: `["open"]`, `limit`: `5` | `total` y los tickets más nuevos, el tuyo primero |
| 4 | `update_incident` | `incident_id`, `title`: `Actualizado desde Playground` | El título nuevo, sigue `open` |
| 5 | `change_incident_status` | `incident_id`, `status`: `in_progress` | `status: in_progress` |
| 6 | `inventory_products` | `office`: `Miami` | Los productos de Miami con su stock |
| 7 | `inventory_products` | `operation`: `update`, `product_id`: uno del paso 6 | **Rechazado**: `read_only` (abajo) |
| 8 | `inventory_products` | `product_id`: el mismo | El mismo stock que antes |

## Intento de escritura en el inventario

La llamada vuelve como resultado de herramienta fallido (`isError: true`), con este texto:

```json
{"error": "read_only", "message": "The inventory is read only through this server: products and stock cannot be created, changed or deleted. Nothing was modified."}
```

El servidor escribe en su registro `tool=inventory_products client=... result=read_only target=<id>`, y a la API de la empresa no llega ninguna petición de escritura.
La misma respuesta recibe un argumento que no es un filtro (`current_stock`, `name`...) y la llamada a una herramienta que escribiría (`update_stock`,
`create_product`...). Las pruebas automáticas (`tests/test_tools.py`) los comprueban todos, y que el stock no cambia.

## Lo que mostró Playground

2026-12-04. La conexión indicó *Streamable HTTP*, servidor `nexova-company-tools`, 6 herramientas, 0 recursos, 0 prompts.

| # | Flujo | Lo que se vio |
| --- | --- | --- |
| 0 | Conectar sin la cabecera | *Authentication required*. Una petición directa a la misma dirección pública respondió `401`, `missing_auth_header` |
| 1 | `create_incident` | `NXV-000101`, `status: open`, `allowed_transitions: in_progress, discarded` |
| 2 | `get_incident` | Correcto (`result=ok` en el registro) |
| 3 | `list_incidents` (`status` open, `limit` 5) | La lista de tickets (`result=ok`) |
| 4 | `update_incident` (`title`) | El título nuevo, sigue `open`. `origin` también cambió, de `internal` a `customer`: ver abajo |
| 5 | `change_incident_status` | `status: in_progress`, `allowed_transitions: resolved, open, discarded` |
| 6 | `inventory_products` (`Miami`, `hardware`) | Producto 2, `NXV-IT-002`, `current_stock: 5`, `minimum_stock: 2` |
| 7 | `inventory_products` (`operation: update`, producto 2) | `{"error": "read_only", ... "Nothing was modified."}` |
| 8 | `inventory_products` (producto 2) | `current_stock: 5`, como antes |

Lo que apareció al hacerlo:

- El formulario envía como texto vacío los campos opcionales sin rellenar. El servidor los rechazó (`invalid_input`) la primera vez que se probó
  `create_incident`; ahora una entrada opcional vacía cuenta como no enviada.
- El formulario deja marcada la primera opción de una elección opcional y la envía: por eso `origin` pasó a `customer` en el flujo 4. El servidor la recibió como
  un valor elegido. Revisa esas opciones antes de ejecutar.
- El `invalid_input` de `list_incidents` fue un valor erróneo escrito en `category`: el servidor dijo qué campo.

Llamadas en el registro del servidor (sin el identificador del cliente):

```
2026-12-04 21:43:29 tool=create_incident        result=ok            target=NXV-000101
2026-12-04 21:46:44 tool=get_incident           result=ok            target=NXV-000101
2026-12-04 21:50:22 tool=list_incidents         result=invalid_input target=-
2026-12-04 21:51:55 tool=list_incidents         result=ok            target=-
2026-12-04 21:54:22 tool=update_incident        result=ok            target=NXV-000101
2026-12-04 21:56:16 tool=change_incident_status result=ok            target=NXV-000101
2026-12-04 22:03:23 tool=inventory_products     result=ok            target=-
2026-12-04 22:04:43 tool=inventory_products     result=read_only     target=2
2026-12-04 22:05:33 tool=inventory_products     result=ok            target=2
```
