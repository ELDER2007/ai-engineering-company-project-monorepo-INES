# `data/pipelines` folder

This folder groups **all data pipelines in the monorepo** related to the company: ingestion, ETL/ELT, cleaning, transformation, and loading into analytical or production systems.

Each subfolder or file under `data/pipelines/` should represent **one pipeline or job set** (for example `sales-etl`, `telemetry-stream`, `customer-segmentation`) and include the required configuration (scripts, orchestration, connectors, schemas, etc.).

- **Main purpose**: consolidate in one place the data movement and transformation logic that powers the company’s applications and analytics.
- **Recommendation**: document pipelines as you add them—their goal, data sources and sinks, dependencies, and how to run them in development, testing, and production.

> _Spanish version: [README.es.md](./README.es.md)._

## `weekly_office_performance` (business performance pipeline)

The weekly report per office and programme for Laura (CEO) and Elena (L&D). Prefect 3 flow, entry point [`pipeline.py`](./pipeline.py), specification [`PIPELINE_DESIGN.md`](./PIPELINE_DESIGN.md), details in [`weekly_office_performance/README.md`](./weekly_office_performance/README.md).

```bash
python data/pipelines/pipeline.py                      # last complete ISO week (demo data on a fresh checkout)
python data/pipelines/pipeline.py --week-start 2026-10-26 --refresh
```

It reads `telemetry_events` (read-only) and writes `reporting.weekly_office_program_performance`; intermediate files go to `data/raw/` and the validation report of each run to `data/eval/`.

To run it on a schedule (Monday 05:00 UTC, correction on Thursday), keep the credentials in Prefect `Secret` blocks and get alerts, see [`deploy.py`](./deploy.py) and the section *En producción* of [`weekly_office_performance/README.md`](./weekly_office_performance/README.md). All of it is optional.

## `rfp_intake` (reception and routing of RFPs)

LangGraph pipeline that receives an RFP in PDF, decides whether it is one and routes it to the departments it needs. Details in [`rfp_intake/README.md`](./rfp_intake/README.md).

## Knowledge base (RAG): `rag.py` and `rag_eval.py`

`rag.py` answers a salesperson's question: `retrieve()`, `generate_answer()` and `query()`. `rag_eval.py` measures Recall@3 ([how](../eval/README.md)). Design, results and known limits: [`docs/rag/rag-design.md`](../../docs/rag/rag-design.md).
