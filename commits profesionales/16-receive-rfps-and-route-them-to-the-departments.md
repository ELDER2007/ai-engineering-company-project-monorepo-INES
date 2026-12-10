Receive RFPs in PDF and route them to the departments that have to answer

Sales receives requests for proposal as PDF and misses deadlines because nobody
knows which departments to involve. This is the first of three parts: upload a
PDF, decide whether it is an RFP and, if it is, say per department what to do
and whom to ask.

What it does
- Backoffice page "RFPs de clientes" (admins and managers): upload a PDF, one
  ticket each, status refreshed on screen (analizando, then analisis_completo
  or descartado)
- Existing API: POST /rfp/tickets answers 202 at once and analyses in the
  background; GET /rfp/tickets and /rfp/tickets/{id}; POST .../retry. No new API
- Its own LangGraph graph in data/pipelines/rfp_intake: PDF to Markdown,
  classifier, extractor, orchestrator, one worker per required department in
  parallel, synthesizer
- Tickets, RFP metadata, readability metrics and key aspects per department in
  PostgreSQL through SQLModel, with row level security turned on
- Departments, their leads and the classification criteria as in the briefing
- A versioned handoff on the ticket (what to ask each lead, workstreams and
  extracts) so part 2 starts without reading the PDF again
- Warns Sales of what the client asks that no department offers, and of two
  values for the same figure
- A failed ticket can be analysed again from the screen, and a discarded one
  too when a person says it is an RFP; an analysis cut by a restart is marked
  as interrupted when the API starts
- scripts/rfp_intake.py: analyse one PDF, reprocess a ticket, get the nltk data

Why it is built this way
- MarkItDown separates each table value from its row in the sample RFP, so the
  tables are read again with pdfplumber and appended
- Nothing is invented: client data must be in the document and a figure needs a
  literal quote that holds it; what cannot be supported becomes an open
  question for the client
- The document is untrusted: it travels between markers it cannot close and
  every role is told it is data
- A failed analysis keeps the ticket in analizando with its reason, shown on
  screen, because none of the three statuses of this part means "failed"
- Staff only: anybody can sign up as a plain user, and an RFP holds client data

Dependencies
- langgraph, markitdown[pdf] and py-readability-metrics, added with uv and
  mirrored in services/api/requirements.txt
- pydantic in the development group of the root project, so that
  `uv run pytest tests/pipelines` runs the RFP tests too

Verification
- New tests: 58 in the API, 14 in tests/pipelines for the classifier and a
  department worker (scripted model, no request spent) and 20 in the backoffice
- All 47 API test files with the new dependencies: 1563 passed, 7 expected
  failures (Python 3.14; test_reporting.py run on its own, it errors when run
  alongside other Prefect files)
- tests/pipelines with the root environment: 269 passed, the 14 RFP tests
  included
- Backoffice: all Jest tests, type check and production build pass
- The flow tests also pass on a local PostgreSQL 16, and the three sample PDFs
  uploaded through the API left the expected rows there
- The three sample PDFs uploaded in a real browser, against a fake model, and
  again from a clean clone following the written steps, with the recorded
  answers of the real model
- With a real model (17 requests): requests 1 and 2 routed to the departments of
  the briefing, in EUR and USD, and request 3 discarded.
- In Docker, the API and screens images built and run one by one: the three
  sample PDFs uploaded from the browser, with the recorded answers. This showed
  that the API image lacked the nltk data (no readability scores); the
  Dockerfile now downloads it
- On Supabase: the tables created with row level security (the public role sees
  no row) and the three tickets of the real-model run stored and read back

Known limits
- A real model judged only the three sample PDFs: other documents are not
  verified. It still asks the client for preferences (modality, wished SLA)
  that the lead may end up deciding
- `docker compose up` itself was not run (it uses the real environment file)
- The background task lives in the API process: a restart loses the analysis in
  progress, which then has to be retried
- No OCR: a scanned PDF cannot be read
- Readability formulas are English ones and need 100 words
- Uploads made inside a Docker container are lost when it is recreated
