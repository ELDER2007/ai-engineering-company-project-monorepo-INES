# `data/eval` folder

This folder is for **evaluation and validation**: evaluation datasets, golden sets, experiment results, metrics, and artifacts used to measure quality for models, RAG, agents, or pipelines.

- **Main purpose**: centralize evaluation inputs and outputs so improvements stay measurable across project milestones.
- **Recommendation**: document each evaluation set (what it measures, how it was built, success criteria) and avoid sensitive data; use synthetic or anonymized data when needed.

> _Spanish version: [README.es.md](./README.es.md)._

## Test questions of the knowledge base (Recall@3)

**State: [`test-queries.json`](./test-queries.json) has 12 questions (the 4 documents, 4 objections, the 2 examples of the statement). Recall@3, measured on 2026-12-02 with the 4Geeks embedding model: 100 %** (12 of 12, all in first place; target 80 %; [details](../../docs/rag/rag-design.md)). The questions were written from the documents **before** any model was chosen: they could not be tuned to improve the figure, and **they must not be changed to pass**.

- **What it measures:** that in at least 80 % of the questions the correct fragment is among the first 3 results of the search.
- **What the file must have:** 8 questions or more, all four documents covered and at least 2 real sales objections from `nexova-objection-handling.es.md`.
- **Format:**

```json
{"queries": [{"id": "q01", "question": "what a salesperson would ask", "source_document": "pricing-model",
              "expected_text": "a sentence COPIED from that document: the fragment that holds it is the correct one", "objection": false}]}
```

- **The correct fragment is named by a sentence**, not by its number, which changes if the cutting changes. So that the figure cannot be inflated, the sentence has to be in the document, be 20 characters or longer and belong to one section only.
- **How it is measured** (code in [`rag_eval.py`](../pipelines/rag_eval.py)): with the real `retrieve()`, 3 results and no threshold, because the order is what is judged. If there is a threshold, it also reports how many correct fragments get through it. With the knowledge base indexed:

```bash
uv run --project services/api --env-file services/api/.env python -m data.pipelines.rag_eval
```

Exit code: 0 if it reaches 80 %, 1 if it does not and 2 if it cannot be measured.
