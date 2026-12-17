# Agente de soporte (LangGraph)

_English version: [README.md](./README.md)._

La base de conocimiento (RAG) y los datos operativos en vivo como un grafo explícito, para poder explicar cada respuesta: qué pasos se ejecutaron, qué produjo cada uno y por qué se tomó
ese camino. No tiene búsqueda ni generación propias: llama a `retrieve()` y `generate_answer()` de [`data/pipelines/rag.py`](../../../data/pipelines/rag.py).

**Estado del trabajo:** el grafo, sus trazas y sus puntos de guardado (checkpoints). Las evaluaciones corren contra trazas grabadas con los modelos reales. Se sirve en `POST /agent/query`.

## El grafo

```mermaid
flowchart TD
  S([START]) --> Q[receive_question]
  Q -->|pregunta vacía| E([END])
  Q -->|hay pregunta| C[choose_sources]
  C -->|ticket| T[lookup_tickets]
  C -->|stock| I[lookup_inventory]
  C -->|conocimiento| R[retrieve]
  T -->|sin datos| TF[ticket_fallback]
  I -->|sin datos| IF[inventory_fallback]
  T --> I
  T --> R
  I --> R
  R -->|hay contexto| G[generate_answer]
  R -->|nada supera el umbral| N[no_information]
  T --> M[compose_answer]
  I --> M
  TF --> M
  IF --> M
  G -->|se usó una herramienta| M
  N -->|se usó una herramienta| M
  G -->|solo conocimiento| E
  N -->|solo conocimiento| E
  M --> E
```

Las fuentes se consultan en este orden, solo si se piden: tickets, inventario, base de conocimiento. Tras un fallback se sigue con la fuente siguiente.

| Nodo | Un solo trabajo |
| --- | --- |
| `receive_question` | Limpiar la pregunta; si está vacía, se para aquí con un error |
| `choose_sources` | Decidir las fuentes y la entrada de cada herramienta ([`routing.py`](./routing.py)) |
| `lookup_tickets` / `lookup_inventory` | Llamar a una herramienta (tickets: como cliente del servidor MCP) |
| `ticket_fallback` / `inventory_fallback` | Decir con honestidad que no se pudo confirmar el dato |
| `retrieve` / `generate_answer` / `no_information` | La base de conocimiento, como en la parte 1 |
| `compose_answer` | Juntar lo que dijo cada fuente (solo si se usó una herramienta) |

**Estado** ([`state.py`](./state.py)): `question`, `sources`, `requests`, `reasons`, `tickets`, `inventory`, `context`, `answer`, `error`. Sin historial.

## Quién decide la fuente

Reglas sobre las palabras de la pregunta ([`routing.py`](./routing.py)): sin coste, siempre iguales, y los motivos quedan en la traza. Un número de ticket
(`NXV-000054`, `ticket 482`) o palabras como incidencia consultan la herramienta de tickets; stock, existencias o unidades, el inventario; palabras de política
junto a ellas añaden la base de conocimiento; lo demás va a la base de conocimiento. **Límite:** una forma de preguntar que las reglas no prevén va a la base
de conocimiento.

### Clasificador con LLM (opcional)

Las reglas son frágiles ante reformulaciones: solo reconocen las palabras que se les dieron. Por eso hay un segundo enrutador, [`llm_router.py`](./llm_router.py),
que le pregunta al modelo qué fuentes hacen falta. Está **apagado por defecto** y se enciende con `AGENT_ROUTER=llm`.

Valoración, con 30 preguntas escritas a propósito para ponerlo a prueba, con su fuente correcta apuntada antes de ejecutar nada
([`agent_routing_cases.json`](../../../tests/pipelines/agent_routing_cases.json)):

| Tipo de pregunta | Ejemplo | Aciertos de las reglas | Aciertos del clasificador |
| --- | --- | ---: | ---: |
| Con las palabras esperadas | "¿Hay stock de portátiles?" | 6 de 6 | 6 de 6 |
| Reformulada | "¿Andamos cortos de ratones?" | 4 de 16 | 16 de 16 |
| Con una palabra que engaña | "¿Cuántas unidades de negocio tiene Nexova?" | 0 de 3 | 3 de 3 |
| Que necesita dos fuentes | "¿Nos sobra algún portátil y cuánto cobramos por un curso de 8 semanas?" | 3 de 5 | 5 de 5 |
| **Total** | | **13 de 30** | **30 de 30** |

Medido el 2026-12-17 con el modelo real (`deepseek-v4-flash`, de 4Geeks). El clasificador tardó una mediana de 2.1 segundos por pregunta (entre 0.7 y 9.4).

**Cómo leerlo:** son 30 preguntas, escritas para este proyecto, cargadas de casos difíciles y medidas en una sola pasada. Muestra que el clasificador resuelve las
reformulaciones que rompen las reglas; no significa que vaya a acertar el 100 % con preguntas reales del equipo. Se evalúa solo la elección de la fuente.

| | Reglas | Clasificador con LLM |
| --- | --- | --- |
| Entiende otras formas de preguntar | No | Sí: lee lo que se pide |
| Coste por pregunta | Ninguno | Una llamada más al modelo |
| Tiempo por pregunta | Inmediato | Se le espera hasta 10 s |
| Mismo resultado siempre | Sí | No está garantizado |
| Si el servicio de modelos se cae | Siguen funcionando | Deciden las reglas, y la traza lo dice |

Al modelo se le confía lo mínimo: responde un JSON que se valida, solo puede elegir entre las tres fuentes y los valores que ya aceptan las herramientas, y el
número de ticket se lee siempre de la pregunta, así que no puede inventarse uno. Si falla, tarda o contesta otra cosa, deciden las reglas.

```bash
uv run python -m support_agent.routing_eval                                  # medir las reglas (gratis)
uv run --env-file .env python -m support_agent.routing_eval --llm            # medir también el clasificador (30 peticiones al modelo)
AGENT_ROUTER=llm uv run --env-file .env python -m support_agent "¿Andamos cortos de ratones?"   # usarlo
```

## Herramientas: datos en vivo, solo lectura

| | Tickets | Inventario |
| --- | --- | --- |
| Código | [`tools/tickets.py`](./tools/tickets.py) + [`tools/mcp_client.py`](./tools/mcp_client.py) | [`tools/inventory.py`](./tools/inventory.py) |
| Lee | `get_incident` / `list_incidents` del [servidor MCP de herramientas](../../../mcps/company-tools-mcp/README.es.md) | `list_assets` del gestor de inventario, en el mismo proceso |
| Entrada → salida ([`tools/contracts.py`](./tools/contracts.py)) | `TicketQuery` → `TicketResult` | `InventoryQuery` → `InventoryResult` |
| Timeout | 6 s | 5 s |

**Los tickets pasan por MCP, y solo por ahí.** El agente es cliente del servidor (`langchain-mcp-adapters`, Streamable HTTP): pide al proveedor OAuth un token con
sus propias credenciales de cliente, solo para `incidents:read` (así el servidor ni siquiera le ofrece las herramientas que escriben), carga las herramientas
que el servidor le ofrece y las llama. La antigua lectura directa del gestor de incidentes se eliminó. El inventario se sigue llamando en el mismo proceso por
su capa de servicio.

| Variable del agente (entorno de la API) | Qué es |
| --- | --- |
| `MCP_SERVER_URL` | Dónde responde el servidor MCP, terminada en `/mcp` |
| `MCP_AUTH_ISSUER`, `MCP_AUTH_ISSUER_TYPE` | El proveedor OAuth (`oidc` por defecto, u `oauth`) |
| `MCP_CLIENT_ID`, `MCP_CLIENT_SECRET` | La aplicación del agente en ese proveedor. Nunca en el repositorio |
| `MCP_RESOURCE_URL` | Audiencia del token, la dirección pública del servidor (por defecto `MCP_SERVER_URL`) |

Están en [`.env.example`](../.env.example). Sin ellas, o si el servidor no responde o rechaza el token, una pregunta sobre un ticket recibe el fallback honesto («No pude confirmar…») y el registro dice
por qué, sin direcciones ni tokens. Solo https (http en la misma máquina).

Ambas herramientas solo leen. Un ticket lleva solo los campos del listado de incidentes (sin descripción, cliente ni correo). Un fallo, un timeout o algo que no
existe es un resultado, y el grafo toma su fallback: **nunca se inventa un estado ni un stock**. Lo que dicen las herramientas se redacta a partir de sus campos
([`messages.py`](./messages.py)), no lo escribe un modelo.

Si piden cambiar o borrar algo ("cierra el ticket…"), el agente dice que solo puede consultar, que no se ha modificado nada, y da el dato actual.

Cuando una pregunta necesita una herramienta **y** la base de conocimiento, al modelo se le indica que la parte en vivo ya está contestada: sin esa nota, el
modelo real escribía que no tenía información sobre el ticket justo debajo de su estado.

## Guardrails

Con un cliente que ha iniciado sesión el agente está protegido en cuatro capas (mensaje, datos, documentos, respuesta): rechaza ataques y tareas que no son de soporte, responde la charla en una línea y vuelve al ticket, y nunca muestra tickets de otra empresa, condiciones comerciales ni credenciales. Se añaden tres nodos (`guard_input`, `chat_reply`, `guard_output`); solo el personal de Nexova (rol `admin` o `manager`) tiene memoria y sin usuario el grafo funciona como antes. `uv run python -m support_agent --assign-client "<empresa>" --user <id>` vincula una cuenta con su empresa. Todo en [`guardrails/README.es.md`](./guardrails/README.es.md).

## Memoria

Con una persona de Nexova identificada (rol `admin` o `manager`), el agente propone recordar correcciones y solo guarda lo que la persona aprueba. Tiene identidad propia (asistente interno de soporte) y usa la base de conocimiento como herramienta de solo lectura. El grafo gana tres nodos (`resolve_proposal`, `assess_statement`, `memory_notes`); sin usuario (las evaluaciones grabadas, la terminal sin `--user`) funciona como antes, con las instrucciones del RAG. Todo en [`memory/README.es.md`](./memory/README.es.md), y los dos ciclos reales en [`memory/EVIDENCE.es.md`](./memory/EVIDENCE.es.md).

## Se compila antes de ejecutarse

`GRAPH` se compila al importar el paquete. `compile_graph()` lanza `GraphStructureError` ante una arista a un nodo que no existe, una arista condicional que no
nombra sus destinos, un nodo al que nadie llega, un nodo sin camino hasta el final o un nodo que declara un campo que el estado no tiene. LangGraph por sí solo
acepta los tres últimos, así que se comprueban en [`graph.py`](./graph.py). Al ejecutar, se detiene un nodo que escriba otro campo u otro tipo.

## Trazas

Cada corrida deja un archivo JSON: identificador, hora, pregunta, estado (`answered`, `no_information`, `fallback`, `rejected`, `failed`), las fuentes usadas en orden (`sources_used`), la respuesta y, por cada nodo en
orden, lo que produjo (de cada fragmento: documento, sección, posición y texto), cuánto tardó y su error. Una corrida fallida dice qué nodo falló y por qué,
sin detalles internos. Los archivos quedan fuera de git y solo los puede leer su dueño, porque contienen la pregunta.

Carpeta: `AGENT_TRACE_DIR`, o `DATA_DIR/agent/traces`, o `services/api/support_agent/traces/`.

## Checkpoints: inspeccionar y retomar

LangGraph guarda el estado después de **cada** paso (SQLite, `checkpoints.sqlite` en la carpeta de las trazas; escrito en disco antes de empezar el siguiente).
Con el identificador de la corrida:

- `--checkpoints` muestra, paso a paso, qué contenía el estado y qué nodo venía después;
- `--resume` continúa una corrida que **falló**, desde su último punto guardado: los nodos que ya habían terminado no se repiten (si el modelo estaba caído, se
  le vuelve a pedir sin repetir la búsqueda). Una corrida terminada no tiene nada que retomar. La traza conserva los dos intentos.

## Endpoint

`POST /agent/query` ([`router.py`](./router.py)), con sesión: `{ "question": "..." }` devuelve `{ "answer": "...", "run_id": "..." }`. El router solo invoca el
grafo. Una pregunta vacía es un `422` con el mensaje del propio grafo; un nodo que falla es un `503` con una frase genérica y el identificador de la corrida en
`X-Agent-Run-Id`, nunca un stack trace. `POST /knowledge/query` sigue igual.

Un límite anterior al agente: leer el archivo de usuarios desde muchos hilos a la vez falla de vez en cuando (`500`) en **todos** los endpoints con sesión de
la API.

## Ejecutarlo

Desde `services/api`, con la configuración del RAG en `.env`, Qdrant encendido y la base de conocimiento cargada ([cómo](../../../docs/rag/rag-design.es.md)):

```bash
uv run --env-file .env python -m support_agent "¿Cuánto cuesta un programa de formación de 8 semanas?"
uv run python -m support_agent --show <identificador>           # la traza
uv run python -m support_agent --checkpoints <identificador>    # el estado guardado en cada paso
uv run --env-file .env python -m support_agent --resume <identificador>
```

## Evaluaciones

Doce casos ([`agent_eval_cases.json`](../../../tests/pipelines/agent_eval_cases.json)), escritos antes de ver ninguna respuesta. Corren contra **trazas
grabadas** del agente real, nunca en vivo:

- **enrutamiento**: solo herramienta (ticket; inventario), solo base de conocimiento, ambas, y el gestor de incidentes no disponible; los nodos ejecutados y
  `sources_used`, en orden;
- **anclaje**: el dato esperado del documento esperado; cada ticket con el estado que dio el gestor y cada producto con su stock; ninguna cifra que no esté en
  los fragmentos, en los datos en vivo o en la pregunta; sin ofrecer descuentos; plazos como promedios;
- **vigencia**: una traza grabada con otras instrucciones, umbral, documentos, reglas o grafo falla y hay que volver a grabarla.

Para grabar, la API y el servidor MCP tienen que estar encendidos (variables de arriba) y los gestores de incidentes e inventario necesitan sus datos (tickets:
`scripts/seed_incidents.py`). La corrida con el gestor de incidentes no disponible se hace apuntando el agente, solo en esa corrida, a una dirección donde no
responde ningún servidor MCP. Las trazas del repositorio se grabaron con los tickets pasando por el servidor MCP, con un proveedor OAuth inventado en la máquina que grabó.

```bash
python -m pytest tests/pipelines/test_agent_evals.py                        # un solo comando, desde la raíz del repositorio
cd services/api && uv run --env-file .env python -m support_agent.record   # volver a grabar las trazas (gasta peticiones al modelo)
```

Son adicionales a las pruebas del RAG, que deben seguir pasando. Una respuesta grabada muestra lo que el modelo dijo esa vez: otra vez puede redactarlo
distinto o equivocarse en una condición.

## Pruebas

Desde la raíz del repositorio, con el entorno de la API (sin modelos ni servidor de Qdrant):

```bash
python -m pytest tests/pipelines/test_agent_graph.py
```
