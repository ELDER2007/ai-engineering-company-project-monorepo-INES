# `rfp_intake`: recepción y enrutamiento de RFPs (parte 1 de 3)

Ventas recibe solicitudes de propuesta (RFP) en PDF. Este pipeline dice si un documento lo es de verdad y, si lo es, qué tiene que hacer cada departamento y a quién preguntar. Reglas de negocio: [`rfp-recepcion.md`](../../../rfp-recepcion.md).

> _English version: [README.md](./README.md)._

## Flujo

```
subida (POST /rfp/tickets) -> ticket `analizando`, PDF guardado, respuesta 202
  en segundo plano:
    convertir (PDF -> Markdown + legibilidad)
      -> clasificar --- no es RFP ---> ticket `descartado`
      -> extraer metadatos
      -> orquestar (solo los departamentos necesarios)
      -> un trabajador por departamento, en paralelo
      -> sintetizar -> ticket `analisis_completo`
```

Es un grafo LangGraph propio ([`graph.py`](./graph.py)), no forma parte de ningún otro agente.

| Archivo | Qué contiene |
| --- | --- |
| `interface.py` | Las únicas funciones que llaman la API y los scripts |
| `graph.py`, `agents.py` | El grafo; las instrucciones, comprobaciones de salida y protecciones de cada rol |
| `llm.py` | La llamada al modelo (compatible con OpenAI) |
| `convert.py`, `metrics.py` | PDF a Markdown; tamaño y legibilidad |
| `departments.py` | `seleccion` (Javier Almeida), `capacitacion` (Elena Vargas), `soporte` (Roberto Díaz) |
| `store.py` | Tablas SQLModel `rfp_tickets`, `rfp_metadata`, `rfp_department_sections` |

## Traspaso a la parte 2

Un ticket en `analisis_completo` guarda un `handoff` (columna de `rfp_tickets`, contrato en [`handoff.py`](./handoff.py)), para que la parte 2 arranque sin volver a leer el PDF:

| Campo | Contenido |
| --- | --- |
| `version`, `next_status` | `1`, `generando_borrador` |
| `ticket_id`, `rfp_id`, `currency` | `EUR` (España), `USD` (Miami) o vacío si no se sabe |
| `metadata`, `overview` | Datos de la RFP y resumen para Ventas |
| `sales_requests` | Por departamento: `owner`, `ask_for` (lo que aporta el responsable, fijado por el briefing), `tasks`, `ask_the_client` |
| `not_covered` | Frases en las que el cliente pide algo que ningún departamento ofrece |
| `workstreams` | Por departamento: `department_id`, `department_name`, `owner`, `extracts`, `key_aspects` |

`interface.ready_for_drafting(engine)` lista los tickets en espera e `interface.get_handoff(engine, ticket_id)` devuelve uno. El Markdown del documento también queda en el ticket. Solo se traspasa un análisis completo.

## Decisiones

- **PDF a Markdown:** MarkItDown, más las tablas leídas otra vez con pdfplumber. MarkItDown lee las tablas por columnas, lo que separa cada valor de su fila.
- **Nada inventado:** el nombre del cliente, la fecha límite, el presupuesto y el contacto solo se guardan si están en el documento. Una cifra necesita una cita literal que la contenga. Las tareas, resúmenes y la visión general con un número que no está en el documento se descartan o se sustituyen, y los huecos de cada departamento quedan como preguntas abiertas.
- **Documento no fiable:** viaja entre marcas que no puede cerrar y a cada rol se le dice que es un dato. Esto reduce el riesgo de inyección de instrucciones; no lo elimina.
- **Análisis fallido:** los tres estados de la parte 1 no incluyen "fallido", así que en la base de datos el ticket sigue en `analizando` con el motivo en `error`. La pantalla no lo muestra como analizando: lo muestra como **Fallido**, con el motivo y un botón para volver a analizarlo.
- **Acceso:** solo `admin` y `manager` (cualquiera puede registrarse como `user`).
- **Base de datos:** la misma que el inventario (`DATABASE_URL`; sin ella, un archivo SQLite). Las tablas tienen sus propios metadatos y, en PostgreSQL, se activa la seguridad por filas (RLS).
- **Archivos:** las subidas van a `data/raw/rfp_intake/` (ignorado por git); `RFP_RAW_DIR` lo cambia.

## Preguntas de diseño

**¿Hay un filtro por complejidad?** No, solo "es o no es una RFP". El briefing pide aceptar y procesar un correo informal que solo necesita un departamento, así que una petición sencilla sigue el mismo grafo con un solo trabajador.

**Una RFP pide un departamento que no está en el briefing.** El orquestador solo trabaja con los tres departamentos. Lo que el cliente pide fuera de ellos se copia literalmente en `not_covered` (también lo que el modelo asigne a un departamento inventado) y el ticket avisa a Ventas. Una frase que no está en el documento se descarta. Si nada encaja en ningún departamento, el análisis falla con ese motivo en vez de adivinar.

**Qué necesita un trabajador, y una cifra que falta.** Los datos comunes (cliente, fecha límite, presupuesto) y los extractos de su departamento, no el documento entero; solo recibe el documento entero cuando no se pudo verificar ningún extracto. Una cifra que falta, o que no coincide con una cita literal, nunca se rellena: queda como pregunta abierta para el cliente.

**Cuándo un documento "no es una RFP", ¿y si es un falso negativo?** El clasificador acepta a un posible cliente que pide propuesta de uno de los tres servicios, de forma formal o informal, y rechaza ofertas de proveedores, spam, candidaturas y facturas. Un ticket descartado muestra el motivo y conserva el PDF y su Markdown. El botón "Sí es una RFP: analizarla" (`POST /rfp/tickets/{id}/retry`) permite que una persona lo corrija; para ese ticket no se vuelve a preguntar al clasificador.

**Dos trabajadores se contradicen.** Cada departamento escribe solo su sección, con un trabajador por departamento, así que no pueden pisarse. El cliente, la fecha límite y el presupuesto salen solo del extractor. Dos valores distintos para la misma cifra dentro de una sección generan una pregunta abierta; entre secciones se le pide al sintetizador que lo diga y no elija. Esto último depende del modelo y no está verificado con uno real.

**Dónde corre el trabajo en segundo plano, y cómo sigue siendo verdad el ticket.** En una tarea en segundo plano de FastAPI, dentro del proceso de la API: un solo proceso, sin otro servicio que levantar. Los resultados se guardan en una sola transacción, así que un fallo no deja nada a medias, y el ticket sigue en `analizando` con el motivo. Si el servidor se detiene a mitad, al arrancar de nuevo marca el ticket como interrumpido. Una cola con su propio proceso (Celery o Prefect, ambos en el repositorio) sería el siguiente paso con más carga o varios procesos de la API.

## Configuración y uso

El modelo necesita `LLM_BASE_URL`, `LLM_API_KEY` y `GENERATION_MODEL_ID` (en `services/api/.env`; para `docker compose`, en el `.env` de la raíz).

```bash
uv run --project services/api python scripts/rfp_intake.py setup      # una vez: datos de nltk para las puntuaciones
cd services/api && uv run uvicorn main:app                            # la API
npm run dev:backoffice                                                # desde la raíz: http://localhost:5174/rfp
```

## Pruebas

```bash
cd services/api && uv run pytest tests/test_rfp_intake_documents.py tests/test_rfp_intake_flow.py
uv run pytest ../../tests/pipelines/test_rfp_intake_classifier.py ../../tests/pipelines/test_rfp_intake_worker.py   # clasificador y trabajador
npm run test:backoffice                                               # desde la raíz
uv run pytest tests/pipelines                                         # desde la raíz, incluye clasificador y trabajador
```

Usan un modelo guionizado, una base de datos temporal y PDF construidos por la propia prueba: no se gasta ninguna petición. Comprueban el código que rodea al modelo, **no** la calidad de lo que responde un modelo real.

## Límites conocidos

- La tarea en segundo plano corre dentro del proceso de la API: un reinicio pierde el análisis en curso (el ticket lo dice y se puede reintentar). Con varios procesos de la API, el arranque de uno marcaría los análisis de los otros hasta que terminen.
- Un PDF escaneado (solo imágenes) no se puede leer: no hay OCR.
- Las fórmulas de legibilidad son de inglés, necesitan 100 palabras y los datos de nltk; sin ellos el ticket tiene el número de palabras pero no puntuaciones.
- La protección de cifras es estricta: una cantidad escrita con letras en el documento y con dígitos por el modelo se convierte en pregunta abierta.
- Solo se analizan los primeros 60.000 caracteres; la visión general lo avisa cuando ocurre.
- Las subidas hechas dentro de un contenedor Docker se pierden al recrearlo (la imagen sí incluye los datos de nltk).
