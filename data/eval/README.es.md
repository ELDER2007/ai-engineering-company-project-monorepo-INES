# Carpeta `data/eval`

Esta carpeta está orientada a **evaluación y validación**: datasets de evaluación, “golden sets”, resultados de experimentos, métricas, y artefactos usados para medir calidad de modelos, RAG, agentes o pipelines.

- **Propósito principal**: centralizar los insumos y salidas de evaluación para asegurar mejoras medibles a lo largo de los hitos del proyecto.
- **Recomendación**: documenta cada set de evaluación (qué mide, cómo se construyó, criterios de éxito) y evita incluir datos sensibles; si es necesario, usa datos sintéticos o anonimizados.

## Preguntas de prueba de la base de conocimiento (Recall@3)

**Estado: [`test-queries.json`](./test-queries.json) tiene 12 preguntas (los 4 documentos, 4 objeciones, las 2 de ejemplo del enunciado). Recall@3, medido el 2026-12-02 con el modelo de embeddings de 4Geeks: 100 %** (12 de 12, todas en primer lugar; objetivo 80 %; [detalles](../../docs/rag/rag-design.es.md)). Las preguntas se escribieron a partir de los documentos **antes** de elegir ningún modelo: no se han podido ajustar para mejorar la cifra, y **no deben cambiarse para aprobar**.

- **Qué mide:** que en al menos el 80 % de las preguntas el fragmento correcto esté entre los 3 primeros resultados de la búsqueda.
- **Qué exige el archivo:** 8 preguntas o más, los cuatro documentos cubiertos y al menos 2 objeciones de venta reales de `nexova-objection-handling.es.md`.
- **Formato:**

```json
{"queries": [{"id": "q01", "question": "lo que preguntaría un vendedor", "source_document": "pricing-model",
              "expected_text": "una frase COPIADA de ese documento: el fragmento que la contiene es el correcto", "objection": false}]}
```

- **El fragmento correcto se señala con una frase**, no con su número, que cambia si cambia el corte. Para que la cifra no salga inflada, la frase tiene que estar en el documento, tener 20 caracteres o más y pertenecer a una sola sección.
- **Cómo se mide** (código en [`rag_eval.py`](../pipelines/rag_eval.py)): con el `retrieve()` real, 3 resultados y sin umbral, porque se juzga el orden. Si hay un umbral, se informa además cuántos fragmentos correctos lo superan. Con la base ya indexada:

```bash
uv run --project services/api --env-file services/api/.env python -m data.pipelines.rag_eval
```

Código de salida: 0 si llega al 80 %, 1 si no llega y 2 si no se puede medir.
