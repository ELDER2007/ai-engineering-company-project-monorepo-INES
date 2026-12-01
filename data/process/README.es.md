# Carpeta `data/process`

Esta carpeta contiene **datos procesados/intermedios** y/o artefactos derivados de los pipelines (por ejemplo: datasets limpios, features, agregados, tablas intermedias o resultados de transformaciones).

- **Propósito principal**: separar claramente los datos “raw” de los datos listos para análisis/modelado/consumo por apps.
- **Recomendación**: documenta qué pipeline genera cada artefacto, su esquema, periodicidad, y cómo se valida su calidad (checks, constraints, tests de datos).

## Base de conocimiento (RAG): `rag.py`

Prepara e indexa los documentos de Nexova: lee [`docs/company-knowledge-base/`](../../docs/company-knowledge-base/README.es.md), los fragmenta, calcula sus vectores y los guarda en Qdrant (`setup()`). Diseño, órdenes y lo que falta: [`docs/rag/rag-design.es.md`](../../docs/rag/rag-design.es.md).
