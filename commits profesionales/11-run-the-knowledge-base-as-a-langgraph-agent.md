Run the knowledge base as a traceable LangGraph agent (part 1 of 2)

The knowledge base worked but was a black box: a question went in, an answer
came out, and nobody could see which decisions were taken. The reasoning is
now an explicit graph, with state, single-purpose nodes, conditional edges,
checkpoints and a trace for every run. The search and the generation of the
RAG are reused, not rewritten.

It builds on the knowledge base branch (pull request #43): merge that first.

Dependencies (services/api)
- uv add langgraph and langgraph-checkpoint-sqlite, and both in
  requirements.txt, which the Docker image installs from

The graph (services/api/support_agent)
- State: question, context, answer, error. No conversation history: each
  question is answered on its own
- receive_question, retrieve, generate_answer and no_information. The nodes
  call retrieve() and generate_answer() of data/pipelines/rag.py; query() is
  never called, so the search is not run twice
- Conditional edges: an empty question ends with its error; when nothing is
  above the threshold it says there is no information without calling a model
- The graph is compiled on import. LangGraph accepts a node nobody reaches, a
  node with no way out and a node that writes a field the state does not have,
  so those are checked too and stop the program with a clear message
- A node that writes another field or another type is stopped while running

Traces and checkpoints
- One JSON file per run: the nodes in order, what each produced, how long it
  took, the models and threshold used, and where it failed, without internal
  details. Outside git and readable by its owner only
- The state is saved to SQLite after every step. A run can be inspected step
  by step, and a failed one resumed without repeating what had finished

Endpoint
- POST /agent/query, next to /knowledge/query, needs a session. It only
  invokes the graph: 422 for an empty question, 503 with a generic sentence
  when a node fails, with the run id in the X-Agent-Run-Id header

Evals (tests/pipelines)
- Six cases written before any answer, run against traces recorded with the
  real models, with one command: the path taken, the expected fact from the
  expected document, no figure that is not in what was retrieved, no discount
  offered, times as averages, no answer without information
- A trace recorded with other instructions, threshold, documents or graph
  fails and has to be recorded again (python -m support_agent.record)
- The checks are tested against made-up bad runs
- In the environment of the root, without langgraph, these tests are left out
  and pytest says so

Verification
- 31 graph tests, 28 eval tests, 20 endpoint tests and the 391 RAG tests,
  unchanged, pass; so do 239 API tests of the route and response contracts,
  the scheduler tests and ruff
- Whole suite from a clean clone without any .env: 2397 passed and 7 expected
  failures in the environment of services/api (67 files), 255 sales forecast
  tests in the environment of the root, 0 failed; 18 skipped because they need
  a throw-away PostgreSQL
- Faults injected into copies of the graph, traces and checkpoints are caught
- The endpoint tried with the real models, and with Qdrant stopped

Known limits
- A recorded answer shows what the model said that time. It may still leave a
  condition out or add an explanation of its own; the evals check facts, not
  every addition
- Traces and checkpoints are not deleted automatically
- Found while testing, older than this work and not fixed here: many requests
  at once can fail with 500 on every signed-in endpoint, because the user
  store (TinyDB) is read from several threads
- The Docker image was not rebuilt with these changes

Pull request: #44
