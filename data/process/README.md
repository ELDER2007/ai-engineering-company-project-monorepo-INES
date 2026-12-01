# `data/process` folder

This folder contains **processed/intermediate data** and/or artifacts produced by pipelines (for example: clean datasets, features, aggregates, intermediate tables, or transformation outputs).

- **Main purpose**: clearly separate “raw” data from data ready for analysis, modeling, or app consumption.
- **Recommendation**: document which pipeline produces each artifact, its schema, refresh cadence, and how quality is validated (checks, constraints, data tests).

> _Spanish version: [README.es.md](./README.es.md)._

## Knowledge base (RAG): `rag.py`

Prepares and indexes Nexova's documents: reads [`docs/company-knowledge-base/`](../../docs/company-knowledge-base/README.md), cuts them into chunks, embeds them and stores them in Qdrant (`setup()`). Design, commands and what is still pending: [`docs/rag/rag-design.md`](../../docs/rag/rag-design.md).
