Give the support agent a memory that only saves what a person approves

Every conversation of the support agent started from nothing: a correction had
to be repeated each time (ticket MEM-092). The agent now proposes, in its own
answer, what is worth remembering, and saves it only if the person says so.

It builds on the MCP server (pull request #46), which builds on #45, #44 and
#43: merge them first, in that order.

Memory (services/api/support_agent/memory)
- SQLite file of its own: the decision and the fact are written in one
  transaction, so nothing is remembered without knowing who approved it. No new
  service and no new dependency. The knowledge base (RAG) is only read
- One model call gives the answer and propuesta_memoria. No second call, no
  other agent, no new graph: three more nodes
- What to evaluate, what may be kept and what never (memoria-agentes.md) are
  code: candidates' data, negotiation salaries and one-off ticket corrections
  are refused, and also commercial conditions, the first thing someone would fake.
  A ticket routing rule may still mention a refund or a payroll salary error
- The reply is classified as approved, edited, rejected or unclear. Doubt,
  silence or a change of topic discard the proposal. One pending per person
- Every proposal stays on record with its message, reply, result, who and when
- Consolidation: what is known is not proposed again, a correction replaces the
  old fact and says so first, what nobody uses for 180 days expires, 200 facts
  and 10 approvals per person and day at most, a false fact can be withdrawn

Agent
- With a signed-in user it has its own identity (internal support assistant)
  and uses the knowledge base as a tool. Without a user it works as before

Verification
- Run with the real models: the three examples of the briefing that must
  propose did, the three that must not were not evaluated, and the approved and
  rejected cycles are in memory/EVIDENCE.es.md, unedited
- The 12 eval traces recorded again: same nodes and states
- Full Python suite from a clean copy without any .env: 2649 passed, 18
  skipped (they need services that were not running, such as PostgreSQL), 7
  expected failures, none failed. The sales tests were not run: untouched

Known limits
- A signed-in person can approve a believable lie: preventing it needs a second
  reviewer, which the assignment leaves out on purpose
- Facts are searched and compared by words, not by meaning
- A correction said without any word of change or repetition is not evaluated
- A name written without the words the rules know is not recognised; nothing is
  saved without a person approving it
- Spanish only
- The 12 evals run the graph without a user: they do not cover the new support
  instructions the API now uses for knowledge-base answers

Pull request: #47
