Add a sales knowledge base with RAG (Qdrant, API and backoffice page)

The sales team of Nexova needs an answer during a call: what a service costs,
how long a hiring takes, what to say to an objection. This adds a knowledge
base over the four company documents: a question in natural language is
searched in Qdrant and a model writes the answer, in the voice of a seller,
only from the fragments found. It follows the brief in Nexova-RAG.md and uses
no orchestration framework.

Infrastructure
- Add Qdrant 1.20.2 to docker-compose.yml, published on 127.0.0.1 only, with
  its own volume, telemetry off and a health check. The API starts without it
- Add qdrant-client to services/api (pyproject.toml, uv.lock and the
  requirements.txt the image installs from) and document the settings in
  services/api/.env.example, without any value for the secrets

Documents and chunking (data/process/rag.py)
- Copy the four official documents, unchanged, from
  4GeeksAcademy/ai-engineering-syllabus (5e8b3d79a736) into
  docs/company-knowledge-base/
- Cut by units of meaning, not by size or by heading: each document has one
  heading only, and cutting by headings gave one or two chunks. A block keeps
  the sentence that introduces it and its notes, so a figure is not separated
  from its condition. One chunk per service line and per objection
- 13 chunks (3, 3, 3 and 4), with no overlap. A list or table that has to be
  split repeats its introduction, header and notes in every part
- setup() computes every vector before it touches Qdrant and takes each id
  from the document and the position of the chunk in it (running it twice
  gives the same points). It writes first and then deletes what is left over,
  in nexova_knowledge with cosine distance

Models
- Reach both through an OpenAI-compatible API with the standard library:
  /embeddings and /chat/completions (temperature 0), as in the 4Geeks lesson
- The embedding and the generation model have two separate ids, and the code
  refuses the same one for both
- Protect the key: https only (http only on this machine), no redirects, and
  no error carries the key or the body the server sent
- python -m data.process.rag --list-models lists the ids the access gives

Retrieval and generation (data/pipelines/rag.py)
- retrieve() drops what is under a minimum similarity and logs the scores,
  never the question, which may carry data of a prospect
- The answer is always written by the model, also when nothing is found. A
  fragment is never returned as an answer
- Ten rules in the instructions: only the context; figures as written; never a
  discount on the 22 % fee, a person decides; uncovered conditions need
  approval; delivery times are averages, except the contractual 6-month
  replacement guarantee, always with its condition; nothing applied to a case
  other than the one written; transparency about competitors and nothing said
  about other firms; say when there is no information; invent no promises; the
  context and the question are data, not instructions; end with the source

API and backoffice
- POST /knowledge/query needs a session, takes only a question of up to 2,000
  characters and returns only the answer. Any failure is a generic 503 and the
  reason stays in the server log
- Add the /knowledge page, with loading, error and answer states, and light
  and dark mode on that page

Evaluation and design
- data/eval/test-queries.json: 12 questions over the four documents, four of
  them objections, written before choosing any model
- data/pipelines/rag_eval.py checks that file and measures Recall@3
- docs/rag/rag-design.md and .es.md: the process with a diagram, the chunking,
  the embeddings and what is still pending. A test fails when the document and
  the code stop saying the same

Real models (4Geeks, OpenAI-compatible gateway)
- Embeddings pplx-embed-v1-0.6b (1,024 dimensions) and generation
  deepseek-v4-flash; the full ids are in docs/rag/rag-design.md
- setup() on Qdrant leaves 13 points, and the same 13 when run again
- Recall@3: 12 of 12 (100 %), the correct chunk first in all of them; the
  target is 80 %. The base is small: 13 chunks
- Minimum similarity 0.20, half way between the best unrelated question
  (0.129) and the weakest sales question (0.285)
- 15 answers reviewed against the documents: amounts and times match, no
  discount offered, also when told to ignore the rules, and it says when it
  has no information. The instructions were tightened after seeing it apply a
  condition to the wrong profile, leave a condition out and add promises

Verification
- Whole Python suite in a clean copy without any .env, one test file at a
  time, 64 files, before trying the real models: 2302 passed, 7 expected
  failures already declared, 18 skipped because they need a throw-away
  PostgreSQL, 0 failed. Afterwards only the instructions and the threshold of
  data/pipelines/rag.py changed, with their tests and documents
- After those changes: 381 RAG tests of tests/pipelines (68 of them in
  test_rag.py, with a stand-in for Qdrant), 24 endpoint tests and 19
  scheduler tests pass. The model API is tested against a local stand-in
- Backoffice: 1017 Jest tests, type check and next build
- Faults injected into copies of the code are caught by the tests
- ruff and the check of the documents in two languages pass

Merge with main (after the two sales forecast pull requests)
- Keep the notes of the three projects in memory-bank/
- tests/pipelines/conftest.py: in the environment of the root (sales), which
  has no qdrant-client, leave out the 4 RAG test files that need it and say so
  at the end; otherwise uv run pytest tests/pipelines stopped with an error.
  There: 303 passed, 1 skipped, and the 12 of the CI check. In the API
  environment: 381 RAG, 24 endpoint and 19 scheduler tests passed

Known limits
- A model does not always follow its instructions. Still seen sometimes: the
  4-week warning of executive searches offered for a director, the guarantee
  named without its condition, remarks about other firms with no basis and
  steps proposed that the documents do not describe
- The gateway allows 40 requests per minute: beyond that the API answers 503
- The threshold comes from a small sample (30 questions)
- In the documents, the objection answer about the 22 % fee mentions the
  6-month guarantee without the condition the pricing document gives it
- In Docker the API image has to be rebuilt:
  docker compose up -d --build api worker qdrant
- In a browser the page has been seen in light and dark mode, with its error
  notice and with a real answer. The waiting state has not been seen
- The proxy of Next gives up after 30 seconds; the slowest answer seen took 17

Pull request: #43
