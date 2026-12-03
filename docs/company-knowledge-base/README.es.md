# Base de conocimiento de Nexova: los documentos fuente

_English version: [README.md](./README.md)._

El asistente del equipo de ventas (RAG) responde a partir de los documentos de **esta carpeta**. `setup()` lee exactamente estos cuatro ([`Nexova-RAG.md`](../../Nexova-RAG.md), sección 2):

| Archivo (con este nombre exacto) | Contenido |
| --- | --- |
| `nexova-service-lines.es.md` | Líneas de servicio |
| `nexova-pricing-model.es.md` | Modelo de tarifas |
| `nexova-hiring-process-sla.es.md` | SLA del proceso de contratación |
| `nexova-objection-handling.es.md` | Manejo de objeciones comunes de prospectos |

**Estado: están.** Copiados sin cambiar un carácter desde el repositorio público [`4GeeksAcademy/ai-engineering-syllabus`](https://github.com/4GeeksAcademy/ai-engineering-syllabus/tree/main/content/contexts/00-general-contexts/nexova) (versión `5e8b3d79a736`), como manda el enunciado. **No se editan a mano**: de ellos sale cada precio, plazo y condición de las respuestas. [`test_rag_corpus.py`](../../tests/pipelines/test_rag_corpus.py) falla si cambia un solo carácter.

- Guárdalos como texto **UTF-8**.
- Cualquier otro archivo de esta carpeta, incluido este, **no** se indexa.
- Son material del curso, publicado por la academia en un repositorio público.

Para ver los fragmentos por documento: `uv run --project services/api python -m data.process.rag --stats` dice cuántos fragmentos da cada uno (sin modelo ni Qdrant). El recorrido completo está en el [documento de diseño](../rag/rag-design.es.md).
