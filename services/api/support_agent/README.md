# Support agent (LangGraph)

_Versión en español: [README.es.md](./README.es.md)._

The knowledge base (RAG) as an explicit graph, so that every answer can be explained: which steps ran, what each one produced and why that path was taken.
It writes no search and no generation of its own: it calls `retrieve()` and `generate_answer()` of [`data/pipelines/rag.py`](../../../data/pipelines/rag.py).

**State of the work:** the graph, its traces and its checkpoints. The evals run against traces recorded with the real models. It is served at `POST /agent/query`.

## The graph

```mermaid
flowchart TD
  S([START]) --> Q[receive_question]
  Q -->|empty question| E([END])
  Q -->|question| R[retrieve]
  R -->|context found| G[generate_answer]
  R -->|nothing above the threshold| N[no_information]
  G --> E
  N --> E
```

| Node | One job | Writes |
| --- | --- | --- |
| `receive_question` | Trim the question; an empty one stops here with an error | `question`, `error` |
| `retrieve` | `retrieve()` of the RAG, with its minimum similarity | `context` |
| `generate_answer` | `generate_answer(question, context)` with that context; it searches nothing | `answer` |
| `no_information` | Say there is no information, **without calling a model** | `answer` |

**State** ([`state.py`](./state.py)): `question`, `context`, `answer`, `error`. No conversation history: each question is answered on its own.

**Difference with `POST /knowledge/query`:** when nothing is found, that endpoint asks the model to say so; the graph answers with a fixed sentence.

## Compiled before it runs

`GRAPH` is compiled when the package is imported. `compile_graph()` raises `GraphStructureError` for an edge to a node that does not exist, a conditional edge
that does not name its targets, a node nobody reaches, a node with no way to the end, or a node that declares a field the state does not have. LangGraph
accepts the last three on its own, so they are checked in [`graph.py`](./graph.py). While running, a node that writes another field or another type is stopped.

## Traces

Every run leaves a JSON file: run id, time, question, status (`answered`, `no_information`, `rejected`, `failed`), the answer and, for each node in order, what
it produced (of each fragment: document, section, position and text), how long it took and its error. A failed run says which node failed and why, without
internal details. The files are outside git and readable by their owner only, because they hold the question asked.

Folder: `AGENT_TRACE_DIR`, or `DATA_DIR/agent/traces`, or `services/api/support_agent/traces/`.

## Checkpoints: inspect and resume

LangGraph saves the state after **every** step (SQLite, `checkpoints.sqlite` in the folder of the traces; on disk before the next step starts). With the run id:

- `--checkpoints` shows, step by step, what the state held and which node came next;
- `--resume` goes on with a run that **failed**, from its last checkpoint: the nodes that had finished are not run again (a model that was down is asked again
  without repeating the search). A finished run has nothing to resume. The trace keeps both attempts.

## Endpoint

`POST /agent/query` ([`router.py`](./router.py)), with a session: `{ "question": "..." }` gives `{ "answer": "...", "run_id": "..." }`. The router only invokes the
graph. An empty question is a `422` with the graph's own message; a node that fails is a `503` with a generic sentence and the run id in `X-Agent-Run-Id`,
never a stack trace. `POST /knowledge/query` stays as it was.

A limit older than the agent: reading the user store from many threads at once fails now and then (`500`) on **every** signed-in endpoint of the API.

## Run it

From `services/api`, with the settings of the RAG in `.env`, Qdrant running and the knowledge base indexed ([how](../../../docs/rag/rag-design.md)):

```bash
uv run --env-file .env python -m support_agent "¿Cuánto cuesta un programa de formación de 8 semanas?"
uv run python -m support_agent --show <run id>           # the trace
uv run python -m support_agent --checkpoints <run id>    # the state saved at every step
uv run --env-file .env python -m support_agent --resume <run id>
```

## Evals

Six cases ([`agent_eval_cases.json`](../../../tests/pipelines/agent_eval_cases.json)), written before any answer: a price, the replacement guarantee, a discount
request, a delivery time, a question outside the knowledge base and an empty question. They run against **recorded traces** of the real agent, never live:

- **path**: the nodes that ran, in order, and that nothing was generated without a retrieval before it;
- **grounding** (the briefing): the expected fact is in the answer, it came from the expected document, no figure appears that is not in the retrieved
  fragments or in the question, no discount is offered, times are given as averages;
- **up to date**: a trace recorded with other instructions, threshold, documents or graph fails and has to be recorded again.

```bash
python -m pytest tests/pipelines/test_agent_evals.py                        # one command, from the repository root
cd services/api && uv run --env-file .env python -m support_agent.record   # record the traces again (spends model requests)
```

They are in addition to the tests of the RAG, which have to keep passing. A recorded answer shows what the model said that time: it may word it differently,
or get a condition wrong, another time.

## Tests

From the repository root, with the environment of the API (no model and no Qdrant server needed):

```bash
python -m pytest tests/pipelines/test_agent_graph.py
```
