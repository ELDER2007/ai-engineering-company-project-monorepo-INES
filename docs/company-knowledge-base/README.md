# Nexova's knowledge base: the source documents

_Versión en español: [README.es.md](./README.es.md)._

The assistant of the sales team (RAG) answers from the documents of **this folder**. `setup()` reads exactly these four ([`Nexova-RAG.md`](../../Nexova-RAG.md), section 2):

| File (this exact name) | Content |
| --- | --- |
| `nexova-service-lines.es.md` | Service lines |
| `nexova-pricing-model.es.md` | Pricing model |
| `nexova-hiring-process-sla.es.md` | SLA of the hiring process |
| `nexova-objection-handling.es.md` | Handling the usual objections of prospects |

**State: they are here.** Copied without changing a character from the public repository [`4GeeksAcademy/ai-engineering-syllabus`](https://github.com/4GeeksAcademy/ai-engineering-syllabus/tree/main/content/contexts/00-general-contexts/nexova) (version `5e8b3d79a736`), as the statement says. **They are not edited by hand**: every price, deadline and condition of the answers comes from them. [`test_rag_corpus.py`](../../tests/pipelines/test_rag_corpus.py) fails if a single character changes.

- Save them as **UTF-8** text.
- Any other file of this folder, this one included, is **not** indexed.
- They are course material, published by the academy in a public repository.

To see the chunks per document: `uv run --project services/api python -m data.process.rag --stats` says how many chunks each one gives (no model and no Qdrant needed). The whole path is in the [design document](../rag/rag-design.md).
