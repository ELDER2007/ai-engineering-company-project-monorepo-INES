Write and evaluate the proposal sections of an RFP, per department

Part 1 leaves each RFP with what every department has to do. Somebody still has
to write the economic proposal and check it against the company rules. This is
the second of three parts: one section per active department, judged and
rewritten until it passes or a person has to take over.

What it does
- Starts from the handoff of part 1 (ticket_id and key aspects); the PDF is
  never read again
- One writer per required department, each in its own branch of a new
  LangGraph graph (rfp_response), so departments do not block each other
- Three evaluators in parallel per section: readability, relevance to what the
  RFP asks, and compliance with section 5 of the briefing
- A section that fails goes back to its writer with one concrete line per
  problem, at most 3 drafts
- A section that runs out of drafts keeps the last one and its evaluation, is
  marked needs_human_review and still reaches part 3; no ticket is discarded
- Ticket statuses generando_borrador, en_evaluación and needs_human_review,
  followed on screen
- Drafts and evaluation_results in PostgreSQL; a versioned handoff to part 3 in
  the new table rfp_draft_results
- Existing API: POST /rfp/tickets/{id}/draft answers 202, and
  GET /rfp/tickets/{id}/draft-handoff. No new API
- The ticket page shows each draft, what every evaluator said and which
  sections are provisional; scripts/rfp_intake.py draft does the same job

Why it is built this way
- What a program can check is checked by a program (the guarantee, the currency
  of the office, the 15 business days, the 24 hour SLA, invented figures); the
  model only judges relevance and lists the names used as references
- Each evaluator only adds its own result to a list and a single node joins
  them, so parallel evaluators never write over each other
- The feedback is built by the code from the problems found, so the writer is
  told what is wrong and what to change
- Something rewriting cannot fix (an unknown office, so an unknown currency)
  goes to a person at once
- A new table for the handoff, so the tables part 1 already created do not
  change

Dependencies
- None new

Verification
- New tests: 45 in the API, 30 in tests/pipelines (rules, writer and
  evaluators, with a compliance failure anchored to a briefing rule) and 8 in
  the backoffice
- API tests: 1514 passed, 7 expected failures. The 7 slow Prefect test files,
  untouched by this change, were not run again
- The 45 tests of this part also pass on a local PostgreSQL 16
- tests/pipelines with the root environment: 299 passed, 1 skipped
- Backoffice: 997 Jest tests, type check and production build pass
- In a real browser, with a local PostgreSQL and a fake model: both statuses of
  the end of the flow, the drafts and their evaluations
- With the real model (26 requests, on local copies of the tickets): both
  departments of request 1 passed; in request 2 a first draft failed for not
  saying the currency, was rewritten with the feedback and passed

Known limits
- The evaluators do not check every claim: in a real run a filler line passed.
  In another the writer added conditions to the guarantee that nothing caught;
  it is now a rule, tested with those sentences, that has not fired on a real
  draft since
- The correction through feedback was seen once with the real model
- A model judges relevance and can be wrong
- Readability formulas are English ones and give no score under 100 words
- No knowledge base (it is optional and lives in a branch not merged yet)
- Part 2 was not run against Supabase; the new table is created when the API
  starts
- The drafting runs in the API process: a restart cuts it and it has to be
  started again
