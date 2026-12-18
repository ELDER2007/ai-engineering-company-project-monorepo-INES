# `rfp_intake`: reception and routing of RFPs (part 1 of 3)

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
