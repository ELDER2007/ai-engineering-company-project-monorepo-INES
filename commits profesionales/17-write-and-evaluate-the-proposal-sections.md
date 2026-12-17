Write and evaluate the proposal sections of an RFP, per department

Part 1 leaves each RFP with what every department has to do. Somebody still has
to write the economic proposal and check it against the company rules. This is
the second of three parts: one section per active department, judged and
rewritten until it passes or a person has to take over.

What it does
- Starts from the handoff of part 1 (ticket_id and key aspects); the PDF is
  never read again
- Three writers, one per department, each with its own instructions and its own
  node of a new LangGraph graph (rfp_response); only the required ones run, in
  parallel
- Three evaluators in parallel per section: readability, relevance to what the
  RFP asks, and compliance with section 5 of the briefing and with the points
  the briefing asks of each department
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
  of the office, the 15 business days, the 24 hour SLA stated as firm, the
  points of each section, invented figures and experience); the model only judges relevance
  and lists the names used as references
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
- New tests: 48 in the API, 55 in tests/pipelines (rules, writers and
  evaluators, with compliance failures anchored to briefing rules) and 12 in the
  backoffice
- API tests: 1517 passed, 7 expected failures. The 7 slow Prefect test files,
  untouched by this change, were not run again
- The 48 API tests of this part also pass on a local PostgreSQL 16
- tests/pipelines with the root environment: 324 passed, 1 skipped
- Backoffice: 1001 Jest tests, type check and production build pass
- In a real browser, with a local PostgreSQL and a fake model: both statuses of
  the end of the flow, the drafts and their evaluations
- With the real model (41 requests, on local copies of the tickets): drafts
  passed and failed, and failed ones were rewritten with the feedback
- The runs with the separate writers found invented experience that no
  evaluator saw and a denial read as a weak SLA; both are fixed and tested
- One draft generated from the backoffice against Supabase (request 2): it
  passed, and it showed that a negotiable SLA was not caught; it is now a rule

Known limits
- With the final instructions the support and training writers were run once
  each and judged only by the program checks; the selection writer was not run
  again after the last change of the currency rule
- The checks look for usual wordings: invented experience or a weak SLA said in
  other words could pass
- A draft can turn the client's deadline into a promise: a person has to
  confirm it
- The format check looks for the words of each point, not for a good answer
- The evaluators do not check every claim: in a real run a filler line passed
- A model judges relevance and can be wrong
- Readability formulas are English ones and give no score under 100 words
- No knowledge base (it is optional and lives in a branch not merged yet)
- The drafting runs in the API process: a restart cuts it and it has to be
  started again
