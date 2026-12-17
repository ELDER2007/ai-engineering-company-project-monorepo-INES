# `rfp_intake`: recepción, enrutamiento y redacción de RFPs (partes 1 y 2 de 3)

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

## Parte 2: redactar y evaluar las secciones

La parte 2 arranca del traspaso de arriba (nunca del PDF) y escribe, para cada departamento activo, su sección de la propuesta económica. Tres evaluadores revisan cada sección, y vuelve a su redactor con comentarios concretos hasta que pasa o se agota el límite de intentos.

```
POST /rfp/tickets/{id}/draft -> ticket `generando_borrador`, respuesta 202
  en segundo plano, en un grafo propio (`rfp_response`, en `response_graph.py`), un nodo por departamento (writer_seleccion, writer_capacitacion, writer_soporte), en paralelo:
    redactar -> legibilidad | pertinencia | cumplimiento (los tres en paralelo) -> decidir
                  ^                                                                  |
                  +---- falla y quedan intentos: comentarios al mismo redactor ------+
    decidir: pasa -> sección `passed`
             falla sin intentos (3), o algo que reescribir no arregla -> sección `needs_human_review`, se conserva el último borrador
  -> ticket `needs_human_review` si alguna sección acabó así, si no `en_evaluación`; se guarda el traspaso a la parte 3
```

| Archivo | Qué contiene |
| --- | --- |
| `response_interface.py` | Lo que llaman la API y los scripts: `claim_for_drafting`, `process_drafting`, `get_draft_handoff`, `ready_for_approval` |
| `response_graph.py` | El grafo: un ciclo por departamento, los tres evaluadores en paralelo, el límite |
| `writers/` | Un redactor por departamento, cada uno en su archivo, con sus instrucciones y su nodo en el grafo: `seleccion.py`, `capacitacion.py`, `soporte.py`; `base.py` tiene lo que comparten (cómo se pide al modelo, la revisión con comentarios) |
| `drafting.py` | Lo que saben un redactor y sus evaluadores (entrada desde el traspaso de la parte 1) y la llamada al redactor del departamento |
| `evaluation.py` | Los tres evaluadores y el `EvaluationResult` estructurado (`compliance.rule_ids` son las reglas comprobadas; cada violación lleva el id de la regla que rompe) |
| `guidelines.py` | La sección 5 del briefing, y los apartados que la sección 2.1 pide a cada departamento, como reglas que comprueba un programa (`rules_for` da las mismas reglas al redactor) |
| `draft_handoff.py` | El contrato con la parte 3 |

**Los evaluadores.** Corren en paralelo sobre el mismo borrador.

- *Legibilidad* (programa): `score` es el Gunning Fog de la librería (vacío con menos de 100 palabras); longitud de las frases (media de 25 palabras como máximo, ninguna de más de 45), longitud de la sección y las puntuaciones de py-readability-metrics cuando la sección tiene 100 palabras (Gunning Fog como tope: las fórmulas son del inglés, así que deciden las longitudes de frase).
- *Pertinencia* (programa + modelo): toda cifra del borrador tiene que estar en el análisis de la RFP (o ser una de las reglas de la empresa: 90, 24, 15) y toda cifra que dio el cliente tiene que aparecer; una afirmación de experiencia o de clientes anteriores de Nexova también suspende, porque la parte 1 nunca da ninguna; el modelo juzga si la sección responde a lo que la RFP pide al departamento. Se le dice que las reglas de la empresa son obligatorias y que dejar algo pendiente es correcto, para que no pida precios que la RFP nunca dio.
- *Cumplimiento* (programa, y el modelo solo para encontrar nombres): las reglas de la sección 5. Garantía de 90 días, precio en la moneda de la sede (EUR para España, USD para Miami, y ninguna otra), ningún cierre de menos de 15 días hábiles en una búsqueda, SLA de respuesta de 24 horas en soporte, como compromiso firme (falla una frase que diga que puede ajustarse o que es aproximado). También comprueba el formato de la sección (`formato-seccion`): tienen que estar los apartados que la sección 2.1 da a cada departamento (roles, tiempo de cierre y horas de consultoría; programa, duración y modalidad; agentes y turnos). Solo cuando el texto habla de referencias o de trabajos pasados se pide al modelo que liste los clientes nombrados como referencia; el propio cliente que pide la propuesta no cuenta.

**Iteraciones.** Como máximo 3 redacciones por sección (`MAX_ITERATIONS`). Un fallo que reescribir no arregla (la RFP no dice dónde tiene su sede el cliente, así que no se puede saber la moneda) manda la sección a una persona de inmediato (`stopped_early`). Una sección que agota sus intentos conserva su último borrador y su última evaluación, queda marcada `needs_human_review` y va igualmente en el traspaso. El ticket nunca se descarta, y una sección no arrastra a las demás.

**Estados** (briefing, sección 2.3): `generando_borrador` mientras se escribe, `en_evaluación` mientras se evalúa, `needs_human_review` cuando una sección agotó sus intentos. El briefing no tiene estado para un ticket cuyas secciones pasaron todas, así que se queda en `en_evaluación` y la fila de `rfp_draft_results` indica que la redacción terminó (`drafted` en el ticket). No se usan estados de la parte 3.

**Dónde se guarda.** Cada sección guarda su borrador en `rfp_department_sections.draft_content` y su evaluación en `evaluation_results` (se actualizan tras cada borrador y cada evaluación, así la pantalla sigue el trabajo). Cuando todas las secciones terminan, el traspaso se escribe en la tabla nueva `rfp_draft_results` (tabla nueva, para que las tablas que la parte 1 ya creó en una base de datos no cambien).

### Traspaso a la parte 3

`GET /rfp/tickets/{id}/draft-handoff` o `response_interface.get_draft_handoff(engine, ticket_id)` (contrato en [`draft_handoff.py`](./draft_handoff.py)); `ready_for_approval(engine)` lista los tickets que esperan.

| Campo | Contenido |
| --- | --- |
| `version`, `ticket_id`, `rfp_id`, `currency`, `client_name`, `max_iterations` | El ticket y el límite usado |
| `needs_human_review` | Los departamentos cuya sección agotó sus intentos |
| `sections[]` | Una por departamento activo, nunca se omite ninguna |
| `sections[].department_id`, `department_name`, `owner` | Quién la aprueba en la parte 3 |
| `sections[].status` | `passed` o `needs_human_review` |
| `sections[].draft_content` | El Markdown del último borrador |
| `sections[].evaluation` | El `EvaluationResult` estructurado de ese borrador, con la forma que pide el ticket (`pass` se escribe `passed`, palabra reservada de Python): `department_id`, `iteration`, `readability {passed, score, details}`, `relevance {passed, missing_aspects[]}`, `compliance {passed, rule_ids[], violations[]}`, `overall_pass` y `feedback_for_generator` (una línea concreta por problema, con qué hacer). Cada bloque trae además `issues` (o `violations`) con `rule`, `problem`, `fix`, `fixable` |
| `sections[].iterations`, `stopped_early`, `history[]` | Cuántas redacciones, si paró antes del límite y todas las evaluaciones del ciclo |

### Uso

```bash
uv run --project services/api python scripts/rfp_intake.py draft <ticket_id>   # gasta peticiones del modelo real
```

En el backoffice, la página del ticket tiene el botón «Generar el borrador de la propuesta» y luego muestra cada borrador, cómo lo juzgó cada evaluador y qué secciones necesitan a una persona.

### Pruebas de la parte 2

```bash
cd services/api && uv run pytest tests/test_rfp_response.py        # evaluadores, ciclo y límite, guardado, estados, HTTP
uv run pytest tests/pipelines/test_rfp_guidelines.py tests/pipelines/test_rfp_response_agents.py   # desde la raíz: reglas de la sección 5, redactores y evaluadores, con sus casos de fallo
npm run test:backoffice                                            # desde la raíz
```

Usan un modelo guionizado, así que no gastan peticiones: comprueban el código que rodea al modelo, no la calidad de lo que escribe un modelo real.

**Con el modelo real** (26 peticiones en dos rondas, sobre copias locales de los tickets analizados, no sobre Supabase):

- Primera ronda (request-1, Vantex): el juez de pertinencia suspendía un borrador por la garantía (que «no pidió el cliente») y por no dar precios que la RFP no tiene. Se cambiaron sus instrucciones (las reglas de la empresa son obligatorias; dejar algo pendiente es correcto) y solo su «no» suspende una sección. Después, las dos secciones pasaron a la primera redacción.
- Segunda ronda: request-1 (EUR) pasó las dos secciones a la primera. En request-2 (soporte, USD) el redactor añadió a la garantía condiciones que nadie dio («cancelar sin coste adicional») y ningún evaluador lo vio, así que pasó a ser una regla de cumplimiento y una instrucción del redactor. Al repetirla, el primer borrador falló (no decía la moneda), el redactor recibió el feedback y el segundo pasó. Quitando a propósito la sede de la entrada, la sección fue a `needs_human_review` de inmediato.

La regla nueva sobre condiciones inventadas está cubierta por pruebas con las frases que escribió el modelo; en la última prueba el redactor no las repitió, así que la regla no se ha disparado todavía con un borrador real.

Después se generó un borrador desde el backoffice contra Supabase (request-2): pasó a la primera, pero decía que el SLA de 24 horas «puede ajustarse» y ningún evaluador lo vio. De ahí salieron la regla del SLA negociable, los redactores separados y la comprobación de formato.

**Los redactores separados con el modelo real** (15 peticiones más, copias locales):

- request-2 (soporte): el primer borrador se dejó la fecha límite del cliente; con los comentarios, el segundo pasó. Decía que el SLA «no es ajustable», repitiendo sus instrucciones, así que se corrigieron la instrucción y la regla (una negación ya no cuenta como debilitarlo).
- La misma solicitud otra vez: el redactor se inventó «hemos trabajado con clientes del sector retail en proyectos similares» y ningún evaluador lo vio, en parte porque la regla de empresa que recibía el redactor llevaba ese mismo ejemplo. Se quitó el ejemplo y ahora un programa rechaza las afirmaciones de experiencia (`pertinencia-experiencia-inventada`).
- request-1: selección pasó a la primera; capacitación falló por no decir la moneda, así que la regla pide decirla aunque el importe esté pendiente.
- Con las instrucciones finales, los redactores de soporte y capacitación se ejecutaron una vez cada uno: los dos pasaron las comprobaciones de programa (el juez de pertinencia no se ejecutó sobre esos dos borradores). El de selección no se ha vuelto a ejecutar tras el último cambio de redacción sobre la moneda.

### Preguntas de diseño de la parte 2

**¿Qué necesita saber cada evaluador, solo su sección o el documento completo?** Solo su sección, nunca el documento. Legibilidad recibe solo el texto del borrador. Cumplimiento recibe el borrador, el departamento, la moneda de la sede y el nombre del cliente. Pertinencia recibe el borrador y lo que la parte 1 encontró para ese departamento (sus aspectos clave, sus extractos y los datos compartidos), no el Markdown de la RFP ni el análisis de otros departamentos. Una prueba comprueba que el evaluador de un departamento no recibe lo de otro.

**¿Cómo evitas que dos evaluadores en paralelo entren en conflicto al escribir en el estado compartido?** No escriben lo mismo. Cada evaluador solo añade su resultado a una lista (un reductor que añade), marcado con la iteración, y ninguno lee lo que escribió otro. Un único nodo, `decide`, corre cuando terminan los tres y es el único que los junta. Cada departamento tiene su propio estado (un grafo por departamento), así que dos secciones nunca se pisan. Las escrituras en la base de datos que siguen el progreso van de una en una (un cerrojo) y el guardado final de secciones, ticket y traspaso es una sola transacción.

**¿Cómo ve Ventas que una sección en `needs_human_review` es provisional?** El ticket pasa al estado `needs_human_review` (etiqueta ámbar y un aviso arriba), y cada sección que agotó sus intentos se dibuja en ámbar con el título «Borrador provisional, necesita revisión humana» y el número de intentos. Bajo el borrador se ve lo que dijo cada evaluador y qué estaba mal. La misma sección llega a la parte 3 con `status: needs_human_review`, su último borrador y su último `EvaluationResult`, y las que pasaron se muestran como pasadas.

**¿El feedback del generador es específico o genérico?** Específico, y lo construye el código: una línea por problema, con el id de la regla, lo que se encontró (con la cifra) y qué cambiar, por ejemplo «[cierre-minimo-15-dias-habiles] La sección compromete un cierre de 10 días hábiles, menos del mínimo de 15. Sube el compromiso de cierre a 15 días hábiles como mínimo.» Las reglas del briefing, las cifras inventadas, las cifras del cliente que faltan y la longitud de las frases dan siempre una línea así. Lo que juzga el modelo en pertinencia depende del modelo: en la primera prueba real pidió precios que la RFP nunca dio y llamó a la garantía «no pedida», que es genérico y erróneo; sus instrucciones se cambiaron después, pero un modelo aún puede equivocarse. Con el modelo real se ha visto una vez: un borrador de soporte que no decía la moneda recibió esa línea, la añadió y pasó a la segunda redacción. Un solo caso es poca evidencia.

### Límites de la parte 2

- Base de conocimiento opcional (RAG): no se usa. Está en otra rama que no está fusionada; las reglas de los lineamientos van escritas en las instrucciones del redactor.
- La redacción también es una tarea en segundo plano del proceso de la API: un reinicio la corta (el ticket lo dice y se puede volver a redactar). Un fallo del modelo deja el ticket donde estaba, con el motivo, y se puede reintentar; si era un nuevo intento sobre un ticket que ya tenía borradores, esos borradores, sus evaluaciones y su traspaso vuelven como estaban.
- El borrador es un primero: no da precios si la RFP no los dice y deja lo que no se sabe como pendiente, a propósito.
- La comprobación de referencias por el modelo solo corre cuando el texto menciona referencias o trabajos pasados; un nombre escrito de otra forma no se ve.
- Las puntuaciones de legibilidad de una sección de menos de 100 palabras no existen (la librería pide 100): deciden las longitudes de frase.
- Lo que juzga un modelo puede ser erróneo, por eso lo que se puede comprobar con código se comprueba con código.
- Un programa busca las formas habituales de experiencia inventada; con otras palabras podría colarse. Un borrador también puede convertir el plazo del cliente en una promesa («el servicio estará operativo antes del 23 de agosto»): una persona tiene que confirmarlo.
- La comprobación de formato busca las palabras de cada apartado: dice que el apartado está, no que esté bien respondido.
- Los evaluadores no comprueban cada afirmación: un borrador puede llevar una línea de relleno que aceptan (en una prueba real, un «SLA» del plazo de la shortlist en una sección de selección). Una persona aún tiene que leerlo, que es lo que hace la parte 3.
