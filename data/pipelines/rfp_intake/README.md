# `rfp_intake`: reception, routing and drafting of RFPs (parts 1 and 2 of 3)

Sales receives requests for proposal (RFPs) as PDF. This pipeline says whether a document really is one and, if so, what each department has to do and whom to ask. Business rules: [`rfp-recepcion.md`](../../../rfp-recepcion.md).

> _Spanish version: [README.es.md](./README.es.md)._

## Flow

```
upload (POST /rfp/tickets) -> ticket `analizando`, PDF saved, answer 202
  background:
    convert (PDF -> Markdown + readability)
      -> classify --- not an RFP ---> ticket `descartado`
      -> extract metadata
      -> orchestrate (only the departments required)
      -> one worker per department, in parallel
      -> synthesize -> ticket `analisis_completo`
```

It is a LangGraph graph of its own ([`graph.py`](./graph.py)), not part of any other agent.

| File | What it holds |
| --- | --- |
| `interface.py` | The only functions the API and the scripts call |
| `graph.py`, `agents.py` | The graph; the instructions, output checks and guards of each role |
| `llm.py` | The call to the model (OpenAI-compatible) |
| `convert.py`, `metrics.py` | PDF to Markdown; size and readability |
| `departments.py` | `seleccion` (Javier Almeida), `capacitacion` (Elena Vargas), `soporte` (Roberto Díaz) |
| `store.py` | SQLModel tables `rfp_tickets`, `rfp_metadata`, `rfp_department_sections` |

## Handoff to part 2

A ticket in `analisis_completo` keeps a `handoff` (column of `rfp_tickets`, contract in [`handoff.py`](./handoff.py)), so part 2 starts without reading the PDF again:

| Field | Content |
| --- | --- |
| `version`, `next_status` | `1`, `generando_borrador` |
| `ticket_id`, `rfp_id`, `currency` | `EUR` (España), `USD` (Miami) or empty when unknown |
| `metadata`, `overview` | Facts of the RFP and summary for Sales |
| `sales_requests` | Per department: `owner`, `ask_for` (what the lead contributes, fixed by the briefing), `tasks`, `ask_the_client` |
| `not_covered` | Sentences in which the client asks for something no department offers |
| `workstreams` | Per department: `department_id`, `department_name`, `owner`, `extracts`, `key_aspects` |

`interface.ready_for_drafting(engine)` lists the tickets waiting and `interface.get_handoff(engine, ticket_id)` returns one. The Markdown of the document stays on the ticket too. Only a complete analysis is handed off.

## Decisions

- **PDF to Markdown:** MarkItDown, plus the tables read again with pdfplumber. MarkItDown reads tables column by column, which separates each value from its row.
- **Nothing invented:** client name, deadline, budget and contact are kept only if found in the document. A figure needs a literal quote that holds it. Tasks, summaries and the overview with a number that is not in the document are dropped or replaced, and department gaps become open questions.
- **Untrusted document:** it travels between markers it cannot close, and every role is told it is data. This lowers the risk of prompt injection; it does not remove it.
- **Failed analysis:** the three statuses of part 1 have none for "failed", so in the database the ticket stays `analizando` with the reason in `error`. The screen does not show it as analysing: it shows it as **Fallido** (failed), with the reason and a button to analyse it again.
- **Access:** only `admin` and `manager` (anybody can sign up as `user`).
- **Database:** the same as the inventory (`DATABASE_URL`, SQLite file without it). The tables have their own metadata and, on PostgreSQL, row level security is turned on.
- **Files:** uploads go to `data/raw/rfp_intake/` (ignored by git); `RFP_RAW_DIR` changes it.

## Design questions

**Is there a filter by complexity?** No, only "is it an RFP". The briefing asks to accept and process an informal email that needs a single department, so a simple request follows the same graph with one worker.

**An RFP asks for a department that is not in the briefing.** The orchestrator only works with the three departments. What the client asks for beyond them is copied word for word into `not_covered` (also what the model hands to a department it made up), and the ticket warns Sales. A sentence that is not in the document is dropped. If nothing at all fits a department, the analysis fails with that reason instead of guessing.

**What a worker needs, and a missing figure.** The shared facts (client, deadline, budget) and the extracts of its department, not the whole document; it gets the whole document only when no extract could be verified. A figure that is missing, or that cannot be matched to a literal quote, is never filled in: it becomes an open question for the client.

**When is a document "not an RFP", and what about a false negative?** The classifier accepts a potential client asking for a proposal for one of the three services, formally or informally, and rejects supplier offers, spam, applications and invoices. A discarded ticket shows the reason and keeps the PDF and its Markdown. The button "Sí es una RFP: analizarla" (`POST /rfp/tickets/{id}/retry`) lets a person overrule it; the classifier is not asked again for that ticket.

**Two workers contradict each other.** Each department writes only its own section, with one worker per department, so they cannot overwrite each other. Client, deadline and budget come from the extractor alone. Two different values for the same figure inside a section raise an open question; across sections the synthesizer is told to say so and not to choose. That last part depends on the model and is not verified with a real one.

**Where does the background work run, and how does the ticket stay true?** In a FastAPI background task inside the API process: one process, no extra service to run. Results are saved in one transaction, so a failure leaves nothing half stored, and the ticket keeps `analizando` with the reason. If the server stops mid-analysis, the next start marks the ticket as interrupted. A queue with its own worker (Celery or Prefect, both in the repo) would be the next step with more load or several API processes.

## Configuration and use

The model needs `LLM_BASE_URL`, `LLM_API_KEY` and `GENERATION_MODEL_ID` (in `services/api/.env`; for `docker compose`, in the root `.env`).

```bash
uv run --project services/api python scripts/rfp_intake.py setup      # once: nltk data for the scores
cd services/api && uv run uvicorn main:app                            # the API
npm run dev:backoffice                                                # from the root: http://localhost:5174/rfp
```

## Tests

```bash
cd services/api && uv run pytest tests/test_rfp_intake_documents.py tests/test_rfp_intake_flow.py
uv run pytest ../../tests/pipelines/test_rfp_intake_classifier.py ../../tests/pipelines/test_rfp_intake_worker.py   # classifier and worker
npm run test:backoffice                                               # from the root
uv run pytest tests/pipelines                                         # from the root, classifier and worker included
```

They use a scripted model, a temporary database and PDFs built by the test: no request is spent. They check the code around the model, **not** the quality of what a real model answers.

## Known limits

- The background task runs inside the API process: a restart loses the analysis in progress (the ticket says so and can be retried). With several API processes, the start of one would mark the analyses of the others until they finish.
- A scanned PDF (images only) cannot be read: there is no OCR.
- Readability formulas are English ones, need 100 words and need the nltk data; without it the ticket has the word count but no scores.
- The number guard is strict: a figure written as a word in the document and as digits by the model is turned into an open question.
- Only the first 60,000 characters are analysed; the overview says so when that happens.
- Uploads made inside a Docker container are lost when it is recreated (the image does include the nltk data).

## Part 2: drafting and evaluating the sections

Part 2 starts from the handoff above (never from the PDF) and writes, for every active department, its section of the economic proposal. Each section is checked by three evaluators and goes back to its writer with concrete feedback until it passes or the limit of iterations is used up.

```
POST /rfp/tickets/{id}/draft -> ticket `generando_borrador`, answer 202
  background, in a graph of its own (`rfp_response`, in `response_graph.py`), one node per department (writer_seleccion, writer_capacitacion, writer_soporte), in parallel:
    generate -> readability | relevance | compliance (the three in parallel) -> decide
                  ^                                                              |
                  +---- failed and tries left: feedback to the same writer ------+
    decide: passed -> section `passed`
            failed with no tries left (3), or nothing a rewrite can fix -> section `needs_human_review`, last draft kept
  -> ticket `needs_human_review` if any section ended so, else `en_evaluación`; the handoff to part 3 is stored
```

| File | What it holds |
| --- | --- |
| `response_interface.py` | What the API and the scripts call: `claim_for_drafting`, `process_drafting`, `get_draft_handoff`, `ready_for_approval` |
| `response_graph.py` | The graph: a loop per department, the three evaluators in parallel, the limit |
| `writers/` | One writer per department, each in its own file with its own instructions and its own node in the graph: `seleccion.py`, `capacitacion.py`, `soporte.py`; `base.py` holds what they share (how the model is asked, the revision with feedback) |
| `drafting.py` | What a writer and its evaluators know (input from the part 1 handoff) and the call to the writer of the department |
| `evaluation.py` | The three evaluators and the structured `EvaluationResult` (`compliance.rule_ids` are the rules checked; each violation carries the id of the rule it breaks) |
| `guidelines.py` | Section 5 of the briefing, and the points section 2.1 asks of each department, as rules a program checks (`rules_for` gives the same rules to the writer) |
| `draft_handoff.py` | The contract with part 3 |

**The evaluators.** They run in parallel over the same draft.

- *Readability* (program): `score` is the Gunning Fog of the library (empty under 100 words); sentence length (average 25 words at most, none over 45), length of the section, and the scores of py-readability-metrics when the section has 100 words (Gunning Fog as a backstop: the formulas are English ones, so the sentence lengths decide).
- *Relevance* (program + model): every figure of the draft has to be in the analysis of the RFP (or be one of the company rules: 90, 24, 15) and every figure the client gave has to appear; a claim of past experience or clients of Nexova fails too, since part 1 never states any; the model judges whether the section answers what the RFP asks of the department. It is told that the company rules are mandatory and that leaving something pending is correct, so it does not ask for prices the RFP never gave.
- *Compliance* (program, plus the model only to find names): the rules of section 5. Guarantee of 90 days, price in the currency of the headquarters (EUR for España, USD for Miami, and no other), no closing time under 15 business days in a search, the 24-hour response SLA in support, stated as a firm commitment (a sentence saying it can be adjusted or is approximate fails). It also checks the format of the section (`formato-seccion`): the points section 2.1 gives each department have to be there (roles, time to close and consulting hours; programme, duration and modality; agents and shifts). The model is asked, only when the text talks about references or past work, to list the clients named as a reference; the prospect itself does not count.

**Iterations.** At most 3 writings per section (`MAX_ITERATIONS`). A failure that a rewrite cannot fix (the RFP does not say where the client is based, so the currency cannot be known) sends the section to a person at once (`stopped_early`). A section that uses up its tries keeps its last draft and its last evaluation, is marked `needs_human_review` and is in the handoff all the same. The ticket is never discarded, and one section does not drag the others.

**Statuses** (briefing, section 2.3): `generando_borrador` while writing, `en_evaluación` while evaluating, `needs_human_review` when a section used its tries. The briefing has no status for a ticket whose sections all passed, so it stays in `en_evaluación` and the row of `rfp_draft_results` tells that the drafting finished (`drafted` in the ticket). Part 3 states are not used here.

**Where it is stored.** Each section keeps its draft in `rfp_department_sections.draft_content` and its evaluation in `evaluation_results` (updated after every draft and every evaluation, so the screen follows the work). When all the sections are done, the handoff is written in the new table `rfp_draft_results` (a new table, so the tables part 1 already created in a database stay as they are).

### Handoff to part 3

`GET /rfp/tickets/{id}/draft-handoff` or `response_interface.get_draft_handoff(engine, ticket_id)` (contract in [`draft_handoff.py`](./draft_handoff.py)); `ready_for_approval(engine)` lists the tickets waiting.

| Field | Content |
| --- | --- |
| `version`, `ticket_id`, `rfp_id`, `currency`, `client_name`, `max_iterations` | The ticket and the limit used |
| `needs_human_review` | The departments whose section used its tries |
| `sections[]` | One per active department, never dropped |
| `sections[].department_id`, `department_name`, `owner` | Who approves it in part 3 |
| `sections[].status` | `passed` or `needs_human_review` |
| `sections[].draft_content` | The Markdown of the last draft |
| `sections[].evaluation` | The structured `EvaluationResult` of that draft, in the shape the ticket asks for (`pass` is written `passed`, a reserved word in Python): `department_id`, `iteration`, `readability {passed, score, details}`, `relevance {passed, missing_aspects[]}`, `compliance {passed, rule_ids[], violations[]}`, `overall_pass` and `feedback_for_generator` (a concrete line per problem, with what to do). Each block also has `issues` (or `violations`) with `rule`, `problem`, `fix`, `fixable` |
| `sections[].iterations`, `stopped_early`, `history[]` | How many writings, whether it stopped before the limit, and every evaluation of the loop |

### Use

```bash
uv run --project services/api python scripts/rfp_intake.py draft <ticket_id>   # spends real model requests
```

In the backoffice, the ticket page has the button "Generar el borrador de la propuesta" and then shows each draft, how each evaluator judged it and which sections need a person.

### Tests of part 2

```bash
cd services/api && uv run pytest tests/test_rfp_response.py        # evaluators, loop and limit, storage, statuses, HTTP
uv run pytest tests/pipelines/test_rfp_guidelines.py tests/pipelines/test_rfp_response_agents.py   # from the root: rules of section 5, writers and evaluators, with their failing cases
npm run test:backoffice                                            # from the root
```

They use a scripted model, so no request is spent: they check the code around the model, not the quality of what a real model writes.

**With the real model** (26 requests in two rounds, on local copies of the analysed tickets, not on Supabase):

- First round (request-1, Vantex): the relevance judge failed a draft for the guarantee (it "was not asked by the client") and for not giving prices the RFP does not have. Its instructions were changed (the company rules are mandatory; pending is correct) and only its "no" fails a section. After that both sections passed at the first writing.
- Second round: request-1 (EUR) passed both sections at the first writing. In request-2 (support, USD) the writer added conditions to the guarantee that nobody gave ("cancel at no extra cost") and no evaluator saw it, so that became a rule of the compliance check and an instruction of the writer. Run again, its first draft failed (it did not say the currency), the writer got the feedback and the second one passed. With the headquarters removed from the input on purpose, the section went to `needs_human_review` at once.

The new rule about invented conditions is covered by tests with the sentences the model wrote; in the last run the writer did not repeat them, so the rule itself has not fired with a real draft.

Later, one draft was generated from the backoffice against Supabase (request-2): it passed at the first writing, but said the 24-hour SLA "can be adjusted" and no evaluator saw it. That led to the rule about a negotiable SLA, to the separate writers and to the format check.

**The separate writers with the real model** (15 more requests, local copies):

- request-2 (support): the first draft left out the client's deadline; with the feedback the second one passed. It said the SLA was "not adjustable", echoing its instructions, so the instruction and the rule were corrected (a denial no longer counts as weakening).
- The same request again: the writer invented "we have worked with clients of the retail sector on similar projects" and no evaluator saw it, partly because the company rule given to the writer had that very example. The example was removed and a program check now rejects claims of past experience (`pertinencia-experiencia-inventada`).
- request-1: selection passed at the first writing; training failed for not saying the currency, so the rule now asks to say it even with the amount pending.
- With the final instructions, the support and training writers were run once each: both passed the program checks (the relevance judge was not run on those two drafts). The selection writer was not run again after the last wording change about the currency.

### Design questions of part 2

**What does each evaluator need to know, only its section or the whole document?** Only its section, never the document. Readability gets the text of the draft alone. Compliance gets the draft, the department, the currency of the headquarters and the client's name. Relevance gets the draft and what part 1 found for that department (its key aspects, its extracts and the shared facts), not the Markdown of the RFP and not the analysis of other departments. A test checks that a department's evaluator does not receive what belongs to another.

**How do two evaluators running in parallel avoid a conflict when writing the shared state?** They do not write the same thing. Each evaluator only adds its own result to a list (a reducer that appends), tagged with the iteration, and none reads what another wrote. A single node, `decide`, runs when the three have finished and is the only one that puts them together. Each department has a state of its own (a graph per department), so two sections never overwrite each other. The writes to the database that follow the progress go one at a time (a lock), and the final save of sections, ticket and handoff is one transaction.

**How does Sales see that a section in `needs_human_review` is provisional?** The ticket takes the status `needs_human_review` (badge in amber and a notice at the top), and each section that used its tries is drawn in amber with the heading "Borrador provisional, necesita revisión humana" and the number of tries. Under the draft it shows what each evaluator said and what was wrong. The same section reaches part 3 with `status: needs_human_review`, its last draft and its last `EvaluationResult`, and the sections that passed are shown as passed.

**Is the writer's feedback specific or generic?** Specific, and it is built by code: one line per problem, with the id of the rule, what was found (with the figure) and what to change, for example "[cierre-minimo-15-dias-habiles] La sección compromete un cierre de 10 días hábiles, menos del mínimo de 15. Sube el compromiso de cierre a 15 días hábiles como mínimo." The rules of the briefing, the invented figures, the missing figures of the client and the sentence length give this kind of line every time. What the model judges in relevance depends on the model: in the first real run it asked for prices the RFP never gave and called the guarantee "not requested", which is generic and wrong; its instructions were changed after that, but a model can still be wrong. With the real model it has been seen once: a support draft that did not say the currency got that line, added it and passed at the second writing. One case is not much evidence.

### Limits of part 2

- Optional knowledge base (RAG): not used. It lives in another branch that is not merged; the rules of the guidelines are written in the writer's instructions instead.
- The drafting is also a background task of the API process: a restart cuts it (the ticket says so and can be drafted again). A model failure keeps the ticket where it was, with the reason, and can be retried; if it was a new try on a ticket that already had drafts, those drafts, their evaluations and their handoff are put back.
- The draft is a first one: it gives no prices unless the RFP states them, and leaves what is unknown as pending, on purpose.
- The reference check by the model only runs when the text mentions references or past work; a name written in another way is not seen.
- The readability scores of a section with fewer than 100 words are not available (the library needs 100): the sentence lengths decide.
- The evaluators are in Spanish for the user and in English for the model; what a model judges can be wrong, which is why the facts that can be checked by code are checked by code.
- A program looks for the usual wordings of invented experience; another wording could get through. A draft can also turn the client's deadline into a promise ("the service will be running before 23 August"): a person has to confirm it.
- The format check looks for the words of each point: it says the point is there, not that it is well answered.
- The evaluators do not check every claim: a draft can carry a filler line they accept (in one real run, an "SLA" of the shortlist in a selection section). A person still has to read it, which is what part 3 does.
