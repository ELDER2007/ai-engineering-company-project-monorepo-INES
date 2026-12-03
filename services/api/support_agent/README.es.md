# Agente de soporte (LangGraph)

_English version: [README.md](./README.md)._

La base de conocimiento (RAG) como un grafo explícito, para poder explicar cada respuesta: qué pasos se ejecutaron, qué produjo cada uno y por qué se tomó
ese camino. No tiene búsqueda ni generación propias: llama a `retrieve()` y `generate_answer()` de [`data/pipelines/rag.py`](../../../data/pipelines/rag.py).

**Estado del trabajo:** el grafo, sus trazas y sus puntos de guardado (checkpoints). Las evaluaciones corren contra trazas grabadas con los modelos reales. Se sirve en `POST /agent/query`.

## El grafo

```mermaid
flowchart TD
  S([START]) --> Q[receive_question]
  Q -->|pregunta vacía| E([END])
  Q -->|hay pregunta| R[retrieve]
  R -->|hay contexto| G[generate_answer]
  R -->|nada supera el umbral| N[no_information]
  G --> E
  N --> E
```

| Nodo | Un solo trabajo | Escribe |
| --- | --- | --- |
| `receive_question` | Limpiar la pregunta; si está vacía, se para aquí con un error | `question`, `error` |
| `retrieve` | El `retrieve()` del RAG, con su similitud mínima | `context` |
| `generate_answer` | `generate_answer(question, context)` con ese contexto; no busca nada | `answer` |
| `no_information` | Decir que no hay información, **sin llamar a ningún modelo** | `answer` |

**Estado** ([`state.py`](./state.py)): `question`, `context`, `answer`, `error`. Sin historial de conversación: cada pregunta se responde por separado.

**Diferencia con `POST /knowledge/query`:** cuando no se encuentra nada, ese endpoint pide al modelo que lo diga; el grafo contesta con una frase fija.

## Se compila antes de ejecutarse

`GRAPH` se compila al importar el paquete. `compile_graph()` lanza `GraphStructureError` ante una arista a un nodo que no existe, una arista condicional que no
nombra sus destinos, un nodo al que nadie llega, un nodo sin camino hasta el final o un nodo que declara un campo que el estado no tiene. LangGraph por sí solo
acepta los tres últimos, así que se comprueban en [`graph.py`](./graph.py). Al ejecutar, se detiene un nodo que escriba otro campo u otro tipo.

## Trazas

Cada corrida deja un archivo JSON: identificador, hora, pregunta, estado (`answered`, `no_information`, `rejected`, `failed`), la respuesta y, por cada nodo en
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

Seis casos ([`agent_eval_cases.json`](../../../tests/pipelines/agent_eval_cases.json)), escritos antes de ver ninguna respuesta: un precio, la garantía de
reemplazo, una petición de descuento, un plazo, una pregunta fuera de la base de conocimiento y una pregunta vacía. Corren contra **trazas grabadas** del
agente real, nunca en vivo:

- **camino**: los nodos que se ejecutaron, en orden, y que no se generó nada sin una búsqueda previa;
- **anclaje** (el briefing): el dato esperado está en la respuesta, vino del documento esperado, no aparece ninguna cifra que no esté en los fragmentos
  recuperados o en la pregunta, no se ofrece ningún descuento y los plazos se dan como promedios;
- **vigencia**: una traza grabada con otras instrucciones, umbral, documentos o grafo falla y hay que volver a grabarla.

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
