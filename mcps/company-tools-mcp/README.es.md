# Servidor MCP de herramientas de la empresa

_English version: [README.md](./README.md)._

Un servidor MCP que expone las herramientas de Nexova (incidencias e inventario) para que cualquier cliente MCP autorizado pueda usarlas. Se apoya en los
servicios que ya existen (`services/api`); no los reemplaza.

**Estado del trabajo:** servidor, OAuth, herramientas, permisos, códigos de error y registro; el [agente de soporte](../../services/api/support_agent/README.es.md) lee los tickets solo por este servidor. Probado en [MCP Playground](./PLAYGROUND.es.md) con un proveedor OAuth real (Auth0) el 2026-12-04.

## Herramientas

Los nombres, campos y valores son los de la API de la empresa (`services/api`; reglas de los tickets en `packages/shared/incidents/contract.json`). Un cliente
descubre todo esto con `tools/list`: cada herramienta lleva su descripción, su esquema de entrada y su esquema de salida (en inglés).

| Herramienta | Qué hace | Permiso | API de la empresa |
| --- | --- | --- | --- |
| `get_incident` | Datos y estado actual de un ticket | `incidents:read` | `GET /api/incidents/{id}` |
| `list_incidents` | Busca tickets por estado y categoría, los más nuevos primero | `incidents:read` | `GET /api/incidents` |
| `create_incident` | Abre un ticket (siempre `open`) | `incidents:write` | `POST /api/incidents` |
| `update_incident` | Cambia el contenido de un ticket `open` o `in_progress`, nunca su estado | `incidents:write` | `PATCH /api/incidents/{id}` |
| `change_incident_status` | Mueve un ticket por su ciclo de vida | `incidents:write` | `PATCH /api/incidents/{id}/status` |
| `inventory_products` | **Consulta** productos y stock; rechaza cualquier cambio | `inventory:read` | `GET /inventory/products`, `/{id}` |

### Entradas

| Herramienta | Entradas (`*` = obligatoria) |
| --- | --- |
| `get_incident` | `incident_id`* (`NXV-000054`) |
| `list_incidents` | `status` y `category` (listas: cualquiera de ellos), `client_company` (nombres que lo contienen), `limit` (1–20, por defecto 10) |
| `create_incident` | `title`*, `description`*, `category`*, `origin`*, `branch`* (`central` si no aplica), `client_company`, `agent_id`, `customer_email` |
| `update_incident` | `incident_id`*, y al menos uno de los campos de `create_incident` |
| `change_incident_status` | `incident_id`*, `status`*, `satisfaction_score` (1–5, solo con `resolved`), `discard_reason` (obligatorio con `discarded`) |
| `inventory_products` | `operation` (solo `read`), `office`, `category`, `product_id` |

- `category` (tickets): `TECHNICAL`, `BILLING`, `ACCESS`, `HR_QUERY`, `COMPLAINT`. `origin`: `customer`, `branch`, `internal`.
- `status`: `open`, `in_progress`, `resolved`, `discarded`. Permitido: `open` → `in_progress`, `discarded`; `in_progress` → `resolved`, `open`, `discarded`; `resolved` o `discarded` → `open`.
- Longitudes: `title` 3–120, `description` 5–1000, `branch` 1–60, `client_company` 1–120, `discard_reason` 5–300 caracteres; `agent_id` como `AGT-08`. Los esquemas
  de entrada también las dicen (las de `packages/shared/incidents/contract.json`).
- `office`: `Valencia`, `Miami`. `category` (inventario): `hardware`, `peripherals`, `office_supplies`, `training_materials`.
- Una entrada opcional que llega vacía (`""` o `[]`) cuenta como no enviada: formularios como el de MCP Playground mandan así los campos en blanco.

### Salidas

- **Ticket** (`get_incident`, `create_incident`, `update_incident`, `change_incident_status`): `id`, `title`, `description`, `category`, `status`, `origin`, `branch`,
  `client_company`, `agent_id`, `satisfaction_score`, `discard_reason`, `allowed_transitions`, `editable`, `created_at`, `updated_at`.
- **`list_incidents`**: `total` e `items` (`id`, `title`, `category`, `status`, `origin`, `branch`, `created_at`, `updated_at`).
- **`inventory_products`**: `total` e `items` (`id`, `name`, `sku`, `category`, `office`, `current_stock`, `minimum_stock`).

El correo del cliente y el historial de un ticket nunca se devuelven.

### El inventario es de solo lectura

Se rechaza explícitamente con el error `read_only`, no solo se omite: otra `operation`, un argumento que no es uno de sus filtros (`current_stock`, `name`...) o
una llamada a una herramienta que escribiría (`update_stock`, `create_product`...). Además, el cliente de inventario del servidor solo sabe hacer `GET`.

## Mínimo privilegio

| Permiso (scope) | Herramientas que abre |
| --- | --- |
| `incidents:read` | `get_incident`, `list_incidents` |
| `incidents:write` | `create_incident`, `update_incident`, `change_incident_status` (no incluye leer) |
| `inventory:read` | `inventory_products`. No existe ningún permiso para escribir en el inventario |

- Se exigen con los `required_scopes` de MCP Auth. MCP Auth los aplica por petición HTTP, así que el servidor lee qué herramienta se llama y usa el control que
  pide su permiso (`company_tools_mcp/access.py`). Cada herramienta lo vuelve a comprobar por su cuenta.
- `tools/list` solo muestra lo que el token puede usar.
- Cada herramienta llega solo al endpoint que necesita; el cliente de inventario no sabe escribir. Los tickets van sin el correo del cliente ni el historial.
- El token del cliente nunca se reenvía a la API de la empresa.
- Límite: la API de la empresa no restringe estas rutas por rol, así que la cuenta de este servidor podría hacer allí más de lo que permiten las herramientas.
  La restricción es este servidor.

## Resultados y errores

Una llamada que sale bien devuelve `isError: false` con los datos en `structuredContent`, según el esquema de salida. Si falla, la respuesta siempre trae un **código** que dice por qué; nunca es un «error» genérico.

### Tabla de códigos de error

| Código | Cómo llega | Cuándo ocurre | Qué hacer |
| --- | --- | --- | --- |
| **Autenticación: ¿quién eres?** | | | |
| `missing_auth_header` | HTTP `401` · JSON-RPC `-32001` | Falta la cabecera `Authorization` | Enviar `Authorization: Bearer <token>` |
| `invalid_auth_header_format` | HTTP `401` · JSON-RPC `-32001` | La cabecera no tiene la forma `Bearer <token>` | Corregir la cabecera |
| `invalid_token` | HTTP `401` · JSON-RPC `-32001` | Token mal formado, caducado (60 s de margen de reloj) o firmado con otra clave; o no se pueden leer las claves del proveedor | Pedir un token nuevo |
| `invalid_issuer` | HTTP `401` · JSON-RPC `-32001` | El token lo emitió otro proveedor | Pedir el token al proveedor de `MCP_AUTH_ISSUER` |
| `invalid_audience` | HTTP `401` · JSON-RPC `-32001` | El token se emitió para otro servicio | Pedir el token con `MCP_RESOURCE_URL` como audiencia |
| **Autorización: ¿puedes?** | | | |
| `missing_required_scopes` | HTTP `403` · JSON-RPC `-32003` | El token es válido, pero no tiene el permiso de esa herramienta (`data.required_scope` dice cuál) | Pedir un token con ese permiso. Reintentar con el mismo no sirve |
| **La petición: ¿está bien hecha?** | | | |
| `request_too_large` | HTTP `413` | La petición pasa de 1 MB | Enviar menos datos |
| `unknown_tool` | `isError: true` | No hay ninguna herramienta con ese nombre | Pedir la lista con `tools/list` |
| `invalid_input` | `isError: true` | Falta un dato o no se acepta (el mensaje dice qué campo) | Corregir ese campo y repetir |
| **Las reglas de la empresa: ¿se puede hacer?** | | | |
| `not_found` | `isError: true` | No existe ese ticket o ese producto | Comprobar el id |
| `conflict` | `isError: true` | El estado del ticket no lo permite (por ejemplo, editar uno resuelto) | Mirar `allowed_transitions` y `editable` con `get_incident` |
| `read_only` | `isError: true` | Se ha intentado crear, cambiar o borrar algo del inventario | Nada: el inventario solo se consulta. No se ha modificado nada |
| **Fallos del servidor: no es culpa del cliente** | | | |
| `upstream_auth` | `isError: true` | La API de la empresa rechaza la cuenta de este servidor | Avisar a quien administra el servidor: revisar `NEXOVA_API_EMAIL` y `NEXOVA_API_PASSWORD` |
| `upstream_unavailable` | `isError: true` | La API de la empresa no responde, tarda más de 5 s o contesta con un error inesperado | Reintentar más tarde. Si se estaba escribiendo, comprobar antes si llegó a hacerse |
| `internal_error` | `isError: true` | Algo inesperado falló dentro del servidor; no se dan detalles al cliente | Avisar a quien administra el servidor y mirar su registro |

### Qué forma tiene la respuesta

**Los `401` y `403`** se rechazan antes de llegar a la herramienta. Llevan la cabecera `WWW-Authenticate` (con `error=`, y `scope=` en un `403`) y un error JSON-RPC, para que un cliente MCP muestre el motivo real:

```json
{"jsonrpc": "2.0", "id": 7, "error": {"code": -32003, "message": "missing_required_scopes: this tool needs the permission 'incidents:write', which the token does not carry",
  "data": {"error": "missing_required_scopes", "required_scope": "incidents:write"}}}
```

**Los `isError: true`** son resultados de la herramienta. Su texto es `{"error": código, "message": ...}` (mensajes en inglés o los de la API):

```json
{"error": "not_found", "message": "Incident not found"}
```

## Registro de las llamadas

Una línea por cada llamada a una herramienta, y por cada petición rechazada con `401` o `403` (logger `nexova.mcp.calls`, en la salida de errores del servidor):

```
2026-12-04 18:40:12,101 INFO nexova.mcp.calls tool=change_incident_status client=nexova-agent subject=agent result=conflict target=NXV-000101 ms=9
2026-12-04 18:40:13,502 INFO nexova.mcp.calls tool=create_incident client=playground subject=agent result=missing_required_scopes target=- ms=-
```

`client` y `subject` salen del token (`-` si no se aceptó), `result` es `ok` o uno de los códigos anteriores, `target` el ticket o producto. Nunca se escriben
argumentos, tokens, correos ni textos de tickets, y se silencian los mensajes de la librería, que repiten lo enviado.

## Transporte

**Streamable HTTP** (`/mcp`): el servidor está pensado para varios clientes remotos (el agente, otros equipos, MCP Playground), que stdio no puede atender, y
HTTP es donde se aplican los tokens de OAuth. Cada petición lleva su token (sin sesiones).

## OAuth ([MCP Auth](https://mcp-auth.dev/), `mcpauth`)

El servidor es un **resource server**: nunca emite tokens, lo hace un proveedor externo OAuth 2.1 / OIDC. No se usan las ayudas de autenticación de FastMCP.

- **Protected Resource Metadata** en `/.well-known/oauth-protected-resource/mcp` (público): a qué proveedor pedir el token.
- **Toda** petición a `/mcp` necesita un JWT bearer firmado por ese proveedor, sin caducar y cuya audiencia sea este servidor. Sin él: `401`, con una cabecera
  `WWW-Authenticate` que apunta a esos datos. No se puede listar ni llamar ninguna herramienta.
- Permisos (scopes): `incidents:read`, `incidents:write`, `inventory:read` (ver Mínimo privilegio).

`mcpauth` queda fijado en `0.2.0b1` (beta): la estable `0.1.1` no tiene Protected Resource Metadata.

## Configuración (variables de entorno)

| Variable | Qué es |
| --- | --- |
| `MCP_AUTH_ISSUER` | Dirección del proveedor OAuth / OIDC (su emisor). Obligatoria |
| `MCP_AUTH_ISSUER_TYPE` | `oidc` (por defecto) u `oauth` |
| `MCP_RESOURCE_URL` | Dirección pública del endpoint de este servidor, terminada en `/mcp`; es también la audiencia que deben llevar los tokens. Obligatoria |
| `MCP_HOST`, `MCP_PORT` | Dónde escucha (por defecto `127.0.0.1:8900`) |
| `NEXOVA_API_URL` | La API de la empresa (por defecto `http://127.0.0.1:8000`) |
| `NEXOVA_API_EMAIL`, `NEXOVA_API_PASSWORD` | La cuenta de **este servidor** en esa API (una propia, no de administrador). Obligatorias |

Sin las obligatorias el servidor no arranca. El token que un cliente presenta a este servidor **nunca** se reenvía a la API de la empresa: el servidor entra con
su propia cuenta. La contraseña no se registra ni se devuelve.

## Ejecutarlo y probarlo

Tiene su propio proyecto `uv` (FastMCP necesita Python 3.11; la API admite 3.10).

```bash
cd mcps/company-tools-mcp
uv run python -m company_tools_mcp     # con las variables anteriores puestas
uv run python -m pytest tests          # OAuth y herramientas de principio a fin: proveedor falso y la API real con datos de usar y tirar
```

Las pruebas arrancan ellas mismas `services/api` (`uv run --project services/api`, o el Python indicado en `NEXOVA_API_PYTHON`), con una carpeta de datos
temporal y sin base de datos: no usan tus datos ni los valores de tu `.env`.

## Probarlo desde fuera

Pasos para MCP Playground, un flujo por herramienta y el intento de escritura en el inventario: [PLAYGROUND.es.md](./PLAYGROUND.es.md). Un token para un cliente:
`uv run python -m company_tools_mcp.get_token` (credenciales de cliente de OAuth; `MCP_CLIENT_ID`, y `MCP_CLIENT_SECRET` o tecleado sin mostrarse).

## Límite conocido

Anterior a este servidor: la API de la empresa puede responder 500 a muchas peticiones autenticadas a la vez. Aquí se ve como `upstream_unavailable`.
