Give the support agent live tools: tickets and inventory (part 2 of 2)

The agent could only search the knowledge base, so asked about a ticket it had
nothing to answer with. Support lives on data that changes all the time, which
does not belong in a vector store. The agent now consults the incident manager
and the inventory manager live, decides by itself which source a question
needs, and says honestly when it cannot confirm something.

It builds on part 1 (pull request #44), which builds on the knowledge base
(#43): merge them first, in that order. No new dependency.

Tools (services/api/support_agent/tools)
- One tool, one job: tickets and inventory, each with a typed input and output
- Both call the service layer of the manager that already exists, in the same
  process, which the statement accepts: no data is copied or made up. Over
  HTTP those services need a session; in process no token is used or stored,
  and the endpoint of the agent requires a session
- Read only. A ticket carries the fields of the incident list only: no
  description, customer or email
- Explicit timeouts: 3 s for tickets, 5 s for the inventory. A failure, a
  timeout or a missing record is an outcome, never an exception

Graph
- choose_sources decides by rules on the words of the question (tickets,
  inventory, knowledge base or several) and writes the reasons in the trace.
  Rules cost nothing and answer the same every time
- New nodes lookup_tickets, lookup_inventory, ticket_fallback,
  inventory_fallback and compose_answer, with conditional edges. Sources are
  consulted in order and a fallback goes on to the next one
- What the tools say is written from their fields, not by a model, so no state
  or stock can be invented
- Asked to change or delete something, the agent says it can only read and
  that nothing was modified. Asking whether a ticket "was closed" is not that
- The trace says which sources were used and in which order (sources_used)

Found by trying it with the real models
- In a question needing a ticket and the knowledge base, the model wrote that
  it had no information about the ticket, right under its state. When a tool
  answered, the model is now told that part is already answered
- The model reworded the condition of the replacement guarantee into a looser
  one; an eval caught it. The instructions of data/pipelines/rag.py now ask for
  the exact words

Routing, tried with questions not used to write the rules
- 17 of 23 at first; after improving the rules, a second batch scored 16 of 18
  on its first try. Those misses are fixed and kept as tests

Evals (tests/pipelines)
- Six new cases, written before any answer: ticket only, inventory only,
  knowledge base only, both, the incident manager unable to read its data, and
  a request to close a ticket
- Every ticket has to be told with the state the manager gave, and every
  product with its stock
- All twelve traces recorded again with the real models

Verification
- Whole suite on a clean copy of the final version without any .env: 2482
  passed and 7 expected failures in the environment of services/api (68
  files), 255 sales forecast tests in the environment of the root, 0 failed;
  18 skipped because they need a throw-away PostgreSQL
- The tools checked against the real managers: same data as the endpoints,
  nothing written, a hung manager ends in the fallback at 3 s and 5 s

Known limits
- The rules do not understand every way of asking: an unforeseen one goes to
  the knowledge base
- A lookup that times out is left to finish in its own thread
- The model may still add a sentence of its own
- Older than this work: many requests at once can fail on signed-in endpoints

Pull request: #45
