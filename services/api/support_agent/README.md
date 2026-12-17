# Support agent (LangGraph)

_Versión en español: [README.es.md](./README.es.md)._

The knowledge base (RAG) and live operational data as an explicit graph, so that every answer can be explained: which steps ran, what each one produced and why that path was taken.
It writes no search and no generation of its own: it calls `retrieve()` and `generate_answer()` of [`data/pipelines/rag.py`](../../../data/pipelines/rag.py).

**State of the work:** the graph, its traces and its checkpoints. The evals run against traces recorded with the real models. It is served at `POST /agent/query`.

## The graph

```mermaid
flowchart TD
  S([START]) --> Q[receive_question]
  Q -->|empty question| E([END])
  Q -->|question| C[choose_sources]
  C -->|ticket| T[lookup_tickets]
  C -->|stock| I[lookup_inventory]
  C -->|knowledge| R[retrieve]
  T -->|no data| TF[ticket_fallback]
  I -->|no data| IF[inventory_fallback]
  T --> I
  T --> R
  I --> R
  R -->|context found| G[generate_answer]
  R -->|nothing above the threshold| N[no_information]
  T --> M[compose_answer]
  I --> M
  TF --> M
  IF --> M
  G -->|a tool was used| M
  N -->|a tool was used| M
  G -->|knowledge only| E
  N -->|knowledge only| E
  M --> E
```

Sources are consulted in this order, only when asked for: tickets, inventory, knowledge base. A fallback also goes on to the next source.

| Node | One job |
| --- | --- |
| `receive_question` | Trim the question; an empty one stops here with an error |
| `choose_sources` | Decide the sources and the input of each tool ([`routing.py`](./routing.py)) |
| `lookup_tickets` / `lookup_inventory` | Call one tool (tickets: as a client of the MCP server) |
| `ticket_fallback` / `inventory_fallback` | Say honestly that the data could not be confirmed |
| `retrieve` / `generate_answer` / `no_information` | The knowledge base, as in part 1 |
| `compose_answer` | Put together what each source said (only when a tool was used) |

**State** ([`state.py`](./state.py)): `question`, `sources`, `requests`, `reasons`, `tickets`, `inventory`, `context`, `answer`, `error`. No conversation history.

## Who decides the source

Rules on the words of the question ([`routing.py`](./routing.py)): free, the same every time, and the reasons go to the trace. A ticket number (`NXV-000054`,
`ticket 482`) or words like incidencia ask the ticket tool; stock, existencias or unidades ask the inventory; words of policy next to them add the knowledge
base; anything else goes to the knowledge base. **Limit:** a way of asking the rules do not foresee goes to the knowledge base.

### LLM classifier (optional)

The rules are fragile against rewording: they only recognise the words they were given. So there is a second router, [`llm_router.py`](./llm_router.py),
which asks the model which sources are needed. It is **off by default** and is turned on with `AGENT_ROUTER=llm`.

The assessment, with 30 questions written on purpose to put it to the test, their correct source noted before running anything
([`agent_routing_cases.json`](../../../tests/pipelines/agent_routing_cases.json)):

| Kind of question | Example | Hits of the rules | Hits of the classifier |
| --- | --- | ---: | ---: |
| With the expected words | "¿Hay stock de portátiles?" | 6 of 6 | 6 of 6 |
| Reworded | "¿Andamos cortos de ratones?" | 4 of 16 | 16 of 16 |
| With a misleading word | "¿Cuántas unidades de negocio tiene Nexova?" | 0 of 3 | 3 of 3 |
| Needing two sources | "¿Nos sobra algún portátil y cuánto cobramos por un curso de 8 semanas?" | 3 of 5 | 5 of 5 |
| **Total** | | **13 of 30** | **30 of 30** |

Measured on 2026-12-17 with the real model (`deepseek-v4-flash`, from 4Geeks). The classifier took a median of 2.1 seconds per question (0.7 to 9.4).

**How to read it:** these are 30 questions, written for this project, loaded with hard cases and measured in a single pass. It shows that the classifier solves the
rewordings that break the rules; it does not mean it will get 100 % of the team's real questions right. Only the choice of the source is evaluated.

| | Rules | LLM classifier |
| --- | --- | --- |
| Understands other ways of asking | No | Yes: it reads what is being asked |
| Cost per question | None | One more model call |
| Time per question | Immediate | Waited for up to 10 s |
| Same result every time | Yes | Not guaranteed |
| If the model service is down | They keep working | The rules decide, and the trace says so |

The model is trusted with as little as possible: it answers a JSON that is validated, it can only choose among the three sources and the values the tools
already accept, and the ticket number is always read from the question, so it cannot invent one. If it fails, is slow or answers anything else, the rules decide.

```bash
uv run python -m support_agent.routing_eval                                  # measure the rules (free)
uv run --env-file .env python -m support_agent.routing_eval --llm            # measure the classifier too (30 model requests)
AGENT_ROUTER=llm uv run --env-file .env python -m support_agent "¿Andamos cortos de ratones?"   # use it
```

## Tools: live data, read only

| | Tickets | Inventory |
| --- | --- | --- |
| Code | [`tools/tickets.py`](./tools/tickets.py) + [`tools/mcp_client.py`](./tools/mcp_client.py) | [`tools/inventory.py`](./tools/inventory.py) |
| Reads | `get_incident` / `list_incidents` of the [company tools MCP server](../../../mcps/company-tools-mcp/README.md) | `list_assets` of the inventory manager, in-process |
| Input → output ([`tools/contracts.py`](./tools/contracts.py)) | `TicketQuery` → `TicketResult` | `InventoryQuery` → `InventoryResult` |
| Timeout | 6 s | 5 s |

**Tickets go through MCP, and only through it.** The agent is a client of the server (`langchain-mcp-adapters`, Streamable HTTP): it asks the OAuth provider for a
token with its own client credentials, for `incidents:read` only (so the server does not even offer it the tools that write), loads the tools the server offers
and calls them. The former direct reading of the incident manager was removed. The inventory is still called in-process through its service layer.

| Setting of the agent (environment of the API) | What it is |
| --- | --- |
| `MCP_SERVER_URL` | Where the MCP server answers, ending in `/mcp` |
| `MCP_AUTH_ISSUER`, `MCP_AUTH_ISSUER_TYPE` | The OAuth provider (`oidc` by default, or `oauth`) |
| `MCP_CLIENT_ID`, `MCP_CLIENT_SECRET` | The application of the agent in that provider. Never in the repository |
| `MCP_RESOURCE_URL` | Audience of the token, the public address of the server (default `MCP_SERVER_URL`) |

They are in [`.env.example`](../.env.example). Without them, or if the server does not answer or refuses the token, a ticket question gets the honest fallback ("No pude confirmar…") and the log says why,
without addresses or tokens. https only (http on the same machine).

Both tools only read. A ticket carries only the fields of the incident list (no description, customer or email). A failure, a timeout or something that does
not exist is an outcome, and the graph takes its fallback: **no state or stock is ever invented**. What the tools say is written from their fields
([`messages.py`](./messages.py)), not by a model.

Asked to change or delete something ("cierra el ticket…"), the agent says it can only read, that nothing was modified, and gives the current data.

When a question needs a tool **and** the knowledge base, the model is told that the live part is already answered: without that note the real model wrote that
it had no information about the ticket, right under its state.

## Guardrails

With a signed-in customer the agent is protected in four layers (message, data, documents, answer): it refuses attacks and tasks that are not support, answers small talk in one line and goes back to the ticket, and never shows another company's tickets, commercial terms or credentials. Three nodes are added (`guard_input`, `chat_reply`, `guard_output`); only Nexova staff (role `admin` or `manager`) have memory, and without a user the graph works as before. `uv run python -m support_agent --assign-client "<company>" --user <id>` links an account to its company. All of it in [`guardrails/README.md`](./guardrails/README.md).

## Memory

With a signed-in member of Nexova staff (role `admin` or `manager`) the agent proposes to remember corrections and only saves what the person approves. It has its own identity (internal support assistant) and uses the knowledge base as a read-only tool. The graph gains three nodes (`resolve_proposal`, `assess_statement`, `memory_notes`); without a user (the recorded evals, the terminal without `--user`) it works as before, with the instructions of the RAG. All of it in [`memory/README.md`](./memory/README.md), and the two real cycles in [`memory/EVIDENCE.es.md`](./memory/EVIDENCE.es.md) (in Spanish, as the agent answers).

## Compiled before it runs

`GRAPH` is compiled when the package is imported. `compile_graph()` raises `GraphStructureError` for an edge to a node that does not exist, a conditional edge
that does not name its targets, a node nobody reaches, a node with no way to the end, or a node that declares a field the state does not have. LangGraph
accepts the last three on its own, so they are checked in [`graph.py`](./graph.py). While running, a node that writes another field or another type is stopped.

## Traces

Every run leaves a JSON file: run id, time, question, status (`answered`, `no_information`, `fallback`, `rejected`, `failed`), the sources used in order (`sources_used`), the answer and, for each node in order, what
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

Twelve cases ([`agent_eval_cases.json`](../../../tests/pipelines/agent_eval_cases.json)), written before any answer. They run against **recorded traces** of the
real agent, never live:

- **routing**: tool only (ticket; inventory), knowledge base only, both, and the incident manager unavailable; the nodes that ran and `sources_used`, in order;
- **grounding**: the expected fact from the expected document; every ticket told with the state the manager gave and every product with its stock; no figure
  that is not in the fragments, the live data or the question; no discount offered; times as averages;
- **up to date**: a trace recorded with other instructions, threshold, documents, rules or graph fails and has to be recorded again.

To record, the API and the MCP server have to be running (settings above) and the incident and inventory managers need their data (tickets:
`scripts/seed_incidents.py`). The run with the incident manager unavailable is made by pointing the agent, for that run only, at an address where no MCP server
answers. The traces in the repository were recorded with the tickets going through the MCP server, with a made-up OAuth provider on the machine that recorded.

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
