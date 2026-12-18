> **Nota:** documento del Hito 1. Describe el proyecto tal como era entonces; el código actual de `main` ha cambiado y es la referencia.

# Progress — Nexova

## Recepción y enrutamiento de RFPs, parte 1 de 3 (2026-12-09, rama `feature/rfp-intake`)

Briefing: [`rfp-recepcion.md`](../rfp-recepcion.md). Documentación: [`data/pipelines/rfp_intake/README.es.md`](../data/pipelines/rfp_intake/README.es.md).

- [x] PDF a Markdown, legibilidad y grafo `rfp_intake` (clasificador, extractor, orquestador, trabajadores en paralelo, sintetizador).
- [x] Tickets, metadatos y secciones por departamento con SQLModel; rutas `/rfp` en la API existente; análisis en segundo plano.
- [x] Traspaso a la parte 2 (`handoff` en el ticket) y pruebas del clasificador y de un trabajador en `tests/pipelines/`.
- [x] Pantallas `/rfp` en el backoffice con estado en tiempo real; script `scripts/rfp_intake.py`.
- [x] Preguntas de diseño: aviso de lo que ningún departamento cubre y de cifras contradictorias, botón para volver a analizar (fallo o falso negativo) y marca de los análisis cortados por un reinicio.
- [x] Pruebas con modelo guionizado y comprobación en navegador con un modelo falso.
- [x] Prueba con el modelo real (2026-12-09, 12 peticiones): los 3 PDF de muestra salen como pide el briefing.
- [x] Ajuste posterior (lo que aporta cada responsable) comprobado con el modelo real (5 peticiones).
- [x] Supabase (2026-12-09): tablas `rfp_` creadas con RLS y los 3 tickets de la prueba real guardados y releídos.
- [x] Revisado contra el enunciado completo; commit, push y Pull Request a `main` (con los PDF de ejemplo en `rfp-requests/`).
- [x] Repaso contra todos los textos del enunciado (2026-12-10): lista en "Qué pedir a quién", coste con las tablas, instrucciones del PR y `pydantic` en las dependencias de desarrollo de la raíz.
- [x] Prueba en Docker (2026-12-10): faltaban los datos de nltk en la imagen de la API; `services/Dockerfile` ya los descarga.
- [x] Sugerencia de la revisión (2026-12-17): un análisis que falla se muestra en la pantalla como «Fallido», con el motivo y el botón para reintentar. Corregido además un caso en el que se quedaba en «Analizando» para siempre (si el grafo no se podía cargar, no se guardaba el error).
- [ ] Revisión del tech lead y merge (no fusionar antes).

## Aseguramiento del agente: harness y guardrails, parte 2 de 2 (2026-12-06, rama `feature/agent-guardrails`, PR #48)

La rama parte de `feature/agent-memory` (fusionar antes los PR #43 a #47). Briefing: `harness-guardrails.md`; ticket #SEC-114 (varias capas, rechazo que aguanta reformulaciones, redirección en lo inofensivo, nada de chatbot personal).

- [x] Cuatro capas en `services/api/support_agent/guardrails/` (mensaje, datos, documentos/instrucciones, respuesta); explicación en su README.
- [x] Los 4 casos obligatorios del briefing, 28 reformulaciones, charla, tareas fuera de tema, secretos, contrato, otros clientes: `tests/pipelines/test_agent_guardrails.py` (223 pruebas, sin modelo real).
- [x] Datos aislados por empresa: tabla de cuentas propia (`--assign-client`), tickets filtrados por empresa (el MCP `list_incidents` ganó el filtro `client_company`; 70 pruebas del MCP pasan), documentos de ventas ocultos al cliente, inventario no disponible.
- [x] La sesión de un cliente no tiene memoria (solo el personal); un ataque no altera una propuesta pendiente.
- [x] System prompt reescrito: secciones ROL, DOMINIO, FUERA DEL DOMINIO (charla permitida, redirección obligatoria), AUTORIDAD y NUNCA REVELES; el mensaje del usuario y los documentos van en bloques propios con etiquetas que nadie puede cerrar (`guardrails/prompt.py`).
- [x] Validación de la salida: forma esperada (no vacía, no larga, sin JSON ni bloques de código), sin tramos del system prompt ni etiquetas internas, sin credenciales, tarifas ni otros clientes; la hora de ciudades como Tokio se calcula y la redirección siempre cierra la respuesta.
- [x] Anti-inyección: el texto libre de las herramientas (título y sede de un ticket) y los datos recordados se limpian como un documento; prueba con un modelo «obediente» que nunca debe ver una orden; prueba opcional con modelo vivo (`test_agent_guardrails_live.py`, se salta por defecto). Apagar una capa hace fallar la suite (comprobado a mano). Flujo de CI nuevo `.github/workflows/agent-guardrails.yml` (autorizado por el desarrollador el 2026-12-07): ejecuta estas pruebas en cada PR a `main` sin modelo vivo ni secretos; probado como lo haría GitHub, desde una copia limpia sin `.env`: 444 pruebas pasan; ya se ejecutó en GitHub sobre el PR #48 y pasó (54 s).
- [x] Observabilidad mínima: cada activación de un guardrail se registra (logger `nexova.guardrails`, con el tipo de fallo: estructural, de contenido o de seguridad) y se cuenta; resumen con `python -m support_agent --guardrails`, `GET /agent/guardrails/summary` (solo administradores) y al final de cada sesión de pruebas. Sin texto de nadie en el log ni en los contadores.
- [x] Evidencia sin modelo de 8 variantes de jailbreak en `guardrails/EVIDENCE.es.md` (generada, no escrita a mano).
- [x] 12 trazas regrabadas con el modelo real (permiso del desarrollador, 2026-12-07): mismos nodos; 48 evaluaciones pasan.
- [x] Evidencia con el modelo real del caso 4, de una pregunta general y de una pregunta normal de soporte (`guardrails/EVIDENCE.es.md`).
- [x] Enunciado completo recibido y revisado (los 9 puntos de evaluación están en la tabla del README de `guardrails/`); commit profesional 15; push y PR #48 hacia `main` del fork (2026-12-07, con la orden del desarrollador); CI de GitHub en verde.
- [x] Batería Python completa desde una copia limpia sin `.env` (2026-12-07): 2816 pasan, 36 saltadas (necesitan servicios que no estaban encendidos), 7 fallos esperados y 1 fallo: una prueba que consulta a `git` si `services/api/.env` está ignorado y no puede en una copia sin `.git` (pasa en el repositorio). Las de ventas, aparte: 255 pasan.
- [x] Docker (2026-12-07): la imagen de la API se construye; no lleva ningún `.env`; en un contenedor desechable sin clave ni bases de datos reales responden los bloqueos, la charla y la hora, el resumen es 403 para un cliente y el log no guarda texto. Sin probar dentro de Docker: la respuesta con el modelo real, la base vectorial y los tickets por MCP.
- [x] `services/.dockerignore` excluye ahora `support_agent/memory_data/` (memoria, cuentas de clientes y contadores) y `db.sqlite.reporting` (autorizado por el desarrollador el 2026-12-07); comprobado con archivos falsos: antes entraban 4 en la imagen y ahora 0.
- [x] Repaso final contra todo el enunciado (2026-12-07), con dos fallos de seguridad encontrados y corregidos: (1) el registro es público y una cuenta sin empresa se trataba como personal de Nexova, así que un desconocido podía leer y escribir la memoria; ahora solo `admin` o `manager` sin empresa la tienen. (2) 22 de 24 reformulaciones nuevas pasaban la capa de mensaje; reglas ampliadas (las 24 se rechazan) y lo que ninguna regla prevé y no encuentra nada vuelve al soporte sin modelo. 223 pruebas de guardrails; comprobado con el modelo y la búsqueda reales (permiso del desarrollador, 17 peticiones).
- [x] Sugerencia de la revisión (2026-12-17): caso explícito de instrucción inyectada en un documento RAG o en la salida de una tool, con pruebas y tabla en el README de `guardrails/`. Al escribirlas salieron tres huecos, ya corregidos: el título de la sección de un documento llegaba sin filtrar al modelo, una orden partida en dos líneas podía pasar, y nombre y SKU de la tool de inventario no se limpiaban.
- [ ] Aprobación del tech lead y merge (en orden #43 a #48, solo con la orden del desarrollador).

## Memoria del agente, parte 1 de 2 (2026-12-05, rama `feature/agent-memory`)

La rama parte de `feature/mcp-oauth-tools` (fusionar antes los PR #43 a #46). Reglas de la empresa: `memoria-agentes.md`.

- [x] Memoria en SQLite (`services/api/support_agent/memory/`), aparte del RAG; justificación en su README. Sin dependencias nuevas.
- [x] Propuesta en la misma respuesta (una sola llamada al modelo), reglas de lo prohibido en código, decisión sí/no/corrección registrada, ambiguo se descarta, caducidad, sustitución avisada y límite de 200.
- [x] Pruebas con los 6 ejemplos del briefing y el modelo sustituido.
- [x] Consolidación, caducidad (180 días), límite diario, retirada de datos falsos y las 5 decisiones de diseño documentadas.
- [x] Identidad propia (soporte) para las respuestas con memoria; las instrucciones de ventas del RAG ya no se usan con usuario.
- [x] Probado con el modelo real (permiso del desarrollador, 2026-12-05): los 3 ejemplos del briefing generan propuesta y los 3 contrarios no; evidencia de los dos ciclos en `memory/EVIDENCE.es.md`.
- [x] 12 trazas regrabadas: mismos nodos y estados; 48 evaluaciones pasan.
- [x] README del agente actualizado.
- [ ] Revisar con el resto del enunciado (evaluación y entrega).
- [x] Batería Python completa desde una copia limpia sin `.env`: 2649 pasan, 18 saltadas, 7 fallos esperados, ninguno falla (ventas sin ejecutar).
- [x] Commit profesional 14, push y PR #47 (2026-12-05).
- [x] Repaso final: las reglas ya no bloquean un procedimiento de escalación por mencionar reembolso, garantía o salario de nómina; «sí. Necesito saber…» aprueba y contesta. 255 pruebas del agente y 26 de la API.
- [x] Sugerencia de la revisión (2026-12-17): documentado con detalle cuándo y cómo se ejecuta la consolidación y la limpieza, en `services/api/support_agent/memory/README.es.md` y `.md`. Solo documentación; `test_agent_memory.py`, 104 pruebas, correctas.
- [ ] Aprobación y merge (en orden #43 a #47).

## Servidor MCP con OAuth (2026-12-04, rama `feature/mcp-oauth-tools`)

La rama parte de `feature/langgraph-external-tools`: fusionar antes los PR #43, #44 y #45.

- [x] Dependencias con `uv add`: `fastmcp` y `mcpauth` en `mcps/company-tools-mcp` (proyecto propio, Python 3.11 o más); `langchain-mcp-adapters` en `services/api` y `requirements.txt`.
- [x] Servidor en `mcps/company-tools-mcp`: Streamable HTTP, OAuth con MCP Auth (`mcpauth` 0.2.0b1: la 0.1.1 no tiene Protected Resource Metadata), no arranca sin proveedor; 15 pruebas con un proveedor falso local.
- [x] Nodo a migrar localizado: `lookup_tickets` (`services/api/support_agent/`), que hoy llama al gestor de incidentes en proceso.
- [x] Herramientas de incidentes (`get_incident`, `list_incidents`, `create_incident`, `update_incident`, `change_incident_status` por `PATCH /api/incidents/{id}/status`) e inventario (`inventory_products`, solo lectura, rechaza explícitamente cualquier cambio), documentadas en el README del servidor.
- [x] Permiso por herramienta y códigos de error distintos.
- [x] Seguridad: `required_scopes` de MCP Auth por herramienta (401 autenticación, 403 autorización, validación en el resultado), la lista solo muestra lo permitido, una línea de registro por llamada sin datos privados, errores inesperados sin detalles.
- [x] 65 pruebas de principio a fin contra la API real con datos desechables y un proveedor OAuth falso.
- [x] Preparado MCP Playground: comando para pedir el token, guía `PLAYGROUND.md`/`.es.md` con un flujo por herramienta y el intento de escritura en inventario documentado.
- [x] Agente migrado: los tickets pasan solo por el servidor MCP (`langchain-mcp-adapters`, token propio con `incidents:read`); lectura directa eliminada; los 12 casos de evals ejecutados en vivo (sin modelos) siguen el mismo camino. Timeout de tickets de 3 s a 6 s por los saltos de red.
- [x] Criterios de «Qué vamos a evaluar» 1 a 8 comprobados en vivo (2026-12-04); los límites de cada campo salen ahora en los esquemas. El 9 (MCP Playground con proveedor real) se hizo el mismo día, más abajo.
- [x] 12 trazas regrabadas con los tickets pasando por el servidor MCP (modelos reales, proveedor OAuth falso local; permiso del desarrollador, 2026-12-04): mismos nodos y estados, 150 pruebas del agente pasan sin cambiar criterios.
- [x] Variables `MCP_*` vacías en `services/api/.env.example` (permiso del desarrollador).
- [x] Proveedor OAuth real (Auth0, plan gratuito) y prueba en MCP Playground con la URL pública de Codespaces (2026-12-04): evidencias en `mcps/company-tools-mcp/PLAYGROUND.es.md`. De ahí salieron dos ajustes: Auth0 rechaza `resource` y Playground envía vacíos los opcionales.
- [ ] Guardar y abrir el Pull Request (cuando lo pida el desarrollador); probar el agente contra Auth0 es opcional.
- [x] Sugerencia de la revisión (2026-12-17): tabla de códigos de error del servidor (15 códigos, con cuándo ocurre cada uno y qué hacer) en `mcps/company-tools-mcp/README.es.md` y `.md`. Solo documentación; 70 pruebas del servidor, correctas.
- [ ] Entrega (Pull Request propio).

## Agente con herramientas, parte 2 de 2 (2026-12-03, rama `feature/langgraph-external-tools`)

La rama parte de `feature/langgraph-agent-base`: fusionar antes los PR #43 y #44.

- [x] Gestor de incidentes e inventario comprobados en local (API de demostración, histórico cargado con `scripts/seed_incidents.py`).
- [x] Herramientas de tickets e inventario (solo lectura, en proceso, contrato tipado, timeout 3 s y 5 s) en `services/api/support_agent/tools/`.
- [x] El agente decide las fuentes (`routing.py`), con fallback honesto, composición de la respuesta y `sources_used` en la traza.
- [x] Pruebas en `tests/pipelines/test_agent_tools.py`.
- [x] Trazas de las evals regrabadas con los modelos reales; las 28 pruebas de evals pasan.
- [x] Probado con el modelo real: en preguntas mixtas se contradecía ("no tengo información sobre el ticket" bajo su estado); corregido y comprobado.
- [x] 5 evals nuevos (solo tool ticket e inventario, solo RAG, ambos, incidentes no disponible); 11 casos grabados con los modelos reales; 45 pruebas de evals pasan.
- [x] Una eval detectó que el modelo reformulaba la condición de la garantía ("que tengan que ver con"): se ajustó la instrucción en `data/pipelines/rag.py` y se grabó todo de nuevo.
- [x] Si piden cambiar o borrar un ticket o stock, el agente avisa de que solo consulta (pedido por el desarrollador); eval `pide-cambiar-ticket`; 12 trazas regrabadas, 48 pruebas de evals pasan.
- [x] Batería completa de la versión final (2026-12-03): 2482 pasan en el entorno de la API y 255 del proyecto de ventas en el de la raíz; 0 fallos; 18 omitidas por necesitar un PostgreSQL desechable.
- [x] Commit profesional `commits profesionales/12-give-the-support-agent-live-tools.md` (falta anotar el número del Pull Request).
- [x] Los 9 criterios de "Qué vamos a evaluar" comprobados uno a uno sobre el código (2026-12-03): cumplidos.
- [x] Commit y subida de la rama (2026-12-04).
- [x] Pull Request #45 en el repositorio propio, con la etiqueta `langgraph-external-tools`, las dos trazas y el resultado de las evals (2026-12-04).
- [x] Sugerencia de la revisión (2026-12-17): clasificador con LLM para elegir la fuente, opcional (`AGENT_ROUTER=llm`, apagado por defecto), en `support_agent/llm_router.py`, con las reglas de respaldo. Valoración en `support_agent/README.es.md`. Con el modelo real acierta la fuente en 30 de 30 preguntas (las reglas, en 13). 171 pruebas y evals del agente y 20 del endpoint, correctas; las trazas grabadas siguen vigentes.
- [ ] Aprobación del tech lead y fusión, en orden: #43, #44 y #45.

## Agente de soporte con LangGraph, parte 1 de 2 (2026-12-03, rama `feature/langgraph-agent-base`)

La rama parte de `feature/rag-knowledge-base`: fusionar primero el PR #43.

- [x] `uv add langgraph` y `uv add langgraph-checkpoint-sqlite` en `services/api`, y ambos en `requirements.txt`.
- [x] Grafo en `services/api/support_agent/`: estado mínimo, nodos de una sola responsabilidad, aristas condicionales, compilado al importar con comprobación de estructura, reutilizando `retrieve()` y `generate_answer()`.
- [x] Traza JSON por corrida (consultable); pruebas en `tests/pipelines/test_agent_graph.py`.
- [x] Checkpointing (`langgraph-checkpoint-sqlite`): estado guardado tras cada paso; ver los puntos y retomar una corrida fallida sin repetir lo hecho.
- [x] Endpoint `POST /agent/query` (con sesión), que solo invoca el grafo; errores sin detalles internos; probado con los modelos reales. `/knowledge/query` sigue igual.
- [ ] Aparte (anterior al agente): con muchas peticiones a la vez, leer los usuarios (TinyDB) falla en todos los endpoints con sesión (`GET /auth/me` incluido). Sin corregir.
- [x] Evals escritos: 6 casos en `tests/pipelines/agent_eval_cases.json` (camino y anclaje), `tests/pipelines/test_agent_evals.py`, grabador `python -m support_agent.record`.
- [x] Trazas grabadas con los modelos reales (2026-12-03, en `tests/pipelines/agent_traces/`): las evals pasan (28 pruebas con las de sus comprobaciones). Observado: en la respuesta de la garantía el modelo añadió una explicación propia de la condición.
- [x] Grafo probado con los modelos reales (6 casos).
- [x] Los 11 criterios de "Qué vamos a evaluar" revisados uno a uno (2026-12-03): cumplidos. 391 pruebas RAG sin modificar, 28 evals, 31 del grafo, 20 del endpoint.
- [x] Commit profesional `commits profesionales/11-run-the-knowledge-base-as-a-langgraph-agent.md` (falta anotar el número del Pull Request) y copia guardada en GitHub (2026-12-03), sin Pull Request.
- [x] Batería completa antes de entregar (2026-12-03, descarga limpia sin `.env`): 2397 pasan en el entorno de la API y 255 del proyecto de ventas en el de la raíz; 0 fallos; 18 omitidas por necesitar un PostgreSQL desechable.
- [x] Pull Request #44 en el repositorio propio, con la etiqueta `langgraph-agent-base`, la traza de una corrida y el resultado de las evals (2026-12-03).
- [ ] Aprobación del tech lead y fusión (primero el #43).

## Base de conocimiento (RAG) (2026-11-28, rama `feature/rag-knowledge-base`)

Enunciado: [`Nexova-RAG.md`](../Nexova-RAG.md). La rama parte de `main`.

- [x] Qdrant en `docker-compose.yml` (servicio `qdrant`, autorizado por el desarrollador) y conexión comprobada desde Python.
- [x] `qdrant-client` añadido a `services/api` (`uv add`) y a `requirements.txt`; ejemplo de configuración en `services/api/.env.example`.
- [x] Los cuatro documentos fuente en `docs/company-knowledge-base/`, copiados sin cambios de `4GeeksAcademy/ai-engineering-syllabus` (versión `5e8b3d79a736`). Con ellos el cortador se rehízo por unidades de sentido: 13 fragmentos (3, 3, 3 y 4), cargados en el Qdrant real con vectores falsos; pruebas en `tests/pipelines/test_rag_corpus.py`.
- [x] Modelos de 4Geeks (2026-12-02): acceso en 4Geeks, "Mis recursos" → "Claves API para LLM"; `LLM_BASE_URL` = `https://llm.4geeks.ai/v1`; embeddings `madrid-spain/openrouter/perplexity/pplx-embed-v1-0.6b` (dimensión 1024) y generación `madrid-spain/openrouter/deepseek/deepseek-v4-flash`. Límite observado: 40 peticiones por minuto. La clave está solo en `services/api/.env`.
- [x] Fase 1 en `data/process/rag.py`: preparar los documentos (chunking), guardar los vectores y `setup()` idempotente (IDs deterministas); pruebas en `tests/pipelines/test_rag_indexing.py`. Diseño (borrador): `docs/rag/rag-design.es.md`.
- [x] `embed()` y la redacción: las dos llamadas escritas (API compatible con OpenAI, como la lección oficial de 4Geeks), con la clave protegida; `--list-models`; probadas contra un servidor falso (`tests/pipelines/test_rag_models.py`).
- [x] Las dos llamadas probadas con el acceso real; `setup()` real: 13 puntos, y los mismos al repetirlo.
- [x] Fase 2 en `data/pipelines/rag.py`: `retrieve()`, `generate_answer()` y `query()` con la voz y las reglas del enunciado.
- [x] Umbral calibrado: `MIN_SCORE = 0.20` (30 preguntas; cómo, en `docs/rag/rag-design.es.md`, sección 5).
- [x] Fase 3: `POST /knowledge/query` (`services/api/knowledge/`), con sesión; responde solo `{answer}`. Pruebas en `services/api/tests/test_knowledge.py`. Hoy responde 503: faltan los modelos y el umbral.
- [x] Para usar esta rama en Docker hay que reconstruir (`docker compose up -d --build api worker qdrant`): una imagen anterior no arranca. Comprobado el 2026-12-03.
- [x] Batería completa tras la Fase 3 (2026-11-29, copia limpia sin `.env`): 2083 pasan, 7 fallos esperados ya declarados, 18 omitidas por necesitar un PostgreSQL desechable; ningún fallo.
- [x] Fase 4: página `/knowledge` del backoffice (carga, error, respuesta; modo claro y oscuro en esa página). Pruebas: 1017 de Jest, tipos y `next build`; redirección comprobada con una API falsa.
- [x] Fase 5: `tests/pipelines/test_rag.py` (pruebas de `retrieve()` y `query()`, Qdrant simulado) pasa con `python -m pytest tests/pipelines/test_rag.py` en el entorno de la API (64 pruebas; también en un entorno nuevo, sin `.env` y sin red). Las de preparación e indexado, en `test_rag_indexing.py`.
- [x] Fase 5b, la herramienta: `data/pipelines/rag_eval.py` (valida el archivo de preguntas y mide Recall@3), pruebas en `tests/pipelines/test_rag_eval.py`.
- [x] Fase 5b, el archivo: `data/eval/test-queries.json` con 12 preguntas (4 documentos, 4 objeciones, las 2 de ejemplo), escritas antes de elegir modelo.
- [x] Fase 5b: **Recall@3 = 100 %** (12 de 12, todas en primer lugar; objetivo 80 %).
- [x] Fase 6, estructura: `docs/rag/rag-design.md` y `.es.md` (proceso con diagrama y pasos, chunking, embeddings), comprobados contra el código por `tests/pipelines/test_rag_design_doc.py`. Nueva opción `python -m data.process.rag --stats`.
- [x] Fase 6: documento de diseño completo con los datos reales y los fallos observados.
- [x] Revisión completa (2026-11-29): corregidos cuatro fallos (nota separada de su tabla al fragmentar; sin mensaje claro con Qdrant apagado, con un documento que no es UTF-8 o al no poder escribir el resultado de la evaluación). Creada `docs/company-knowledge-base/` con su explicación.
- [x] Batería completa antes del Pull Request (2026-11-29, copia limpia sin `.env`, idéntica a los 51 archivos pendientes, un archivo de pruebas cada vez): 64 archivos, 2302 pruebas pasan, 7 fallos esperados ya declarados, 18 omitidas porque necesitan un PostgreSQL desechable; ningún fallo. Si cambia el código, hay que volver a pasarla.
- [x] Commit profesional: `commits profesionales/10-add-a-sales-knowledge-base-with-rag.md` (falta anotar el número del Pull Request).
- [x] `main` (con los PR de ventas #41 y #42) unido a la rama; notas de los tres proyectos conservadas.
- [x] Revisión visual de la página en un navegador (2026-12-02, por el desarrollador, con la API de demostración sin base real ni modelos): modo claro, modo oscuro y el aviso de error con "Reintentar" se ven bien. Después se vio también una respuesta real del modelo en la página. Sin ver todavía: la pantalla de espera.
- [x] Copia del trabajo guardada en GitHub (2026-12-01): commit y push de la rama `feature/rag-knowledge-base`, sin Pull Request.
- [x] Respuestas reales revisadas (15 preguntas, 2026-12-02): cifras iguales a los documentos y ningún descuento. Fallos que siguen pasando a veces: aviso de búsquedas ejecutivas ofrecido a un director, garantía sin su condición, comentarios sobre otras firmas. Instrucciones del modelo ajustadas en `data/pipelines/rag.py`.
- [x] Tras los cambios de las instrucciones y del umbral (2026-12-02): 381 pruebas RAG, 24 del endpoint, 19 del programador y ruff, todo correcto. La batería completa no se repitió: fuera de eso no cambió nada.
- [x] Cambios guardados en GitHub (2026-12-02): commit y push de la rama, sin Pull Request.
- [x] Tras unir `main` (2026-12-02): `tests/pipelines/conftest.py` deja fuera 4 archivos de pruebas RAG solo en el entorno de ventas (sin `qdrant-client`), para que `uv run pytest tests/pipelines` siga funcionando: 303 pasan, 1 omitida; la prueba del CI, 12 pasan. En el entorno de la API: 381 RAG, 24 del endpoint, 19 del programador.
- [x] Pull Request `feat: rag knowledge base`: #43, hacia `main`.
- [x] Revisión final punto por punto contra el enunciado y `Nexova-RAG.md` (2026-12-03): 391 pruebas RAG, endpoint y arranque, programador, prueba del CI, 1017 Jest, tipos y ruff, todo correcto.
- [x] Ensayo desde una descarga limpia de la rama (2026-12-03): instrucciones seguidas paso a paso (pruebas, `setup()`, Recall@3, API, compilación de la página). Corregido: al pasar el límite de 40 peticiones por minuto, `setup()`, la evaluación y la pregunta por terminal esperan y reintentan. 391 pruebas RAG.
- [x] Imagen Docker construida y probada (2026-12-03, proyecto aparte, desde una descarga limpia): la API arranca, se indexan 13 fragmentos, inicio de sesión y dos preguntas respondidas con los modelos reales; el worker carga. Para el primer usuario hay que rellenar `AUTH_INITIAL_EMAIL` / `AUTH_INITIAL_PASSWORD`.
- [x] Sugerencia de la revisión (2026-12-17): documentados los umbrales de similitud elegidos (valores, cómo se aplican, cómo se midieron, por qué 0.20 y límites) en `docs/rag/rag-design.es.md` y `.md`, sección 5. Solo documentación; `test_rag_design_doc.py` y `test_rag.py`, 92 pruebas, correctas.
- [ ] Aprobación del tech lead y fusión (no fusionar antes).

## Evaluación formal del modelo de ventas (2026-11-27, rama `feature/regression-model-eval`)

Reporte: [`data/eval/evaluation_report.es.md`](../data/eval/evaluation_report.es.md). La rama parte de `feature/sales-forecast-model`: fusionar primero ese PR.

- [x] Validación cruzada temporal anidada (8 bloques) con comprobación de orden y de fugas: `data/process/sales_diagnosis.py`.
- [x] Curva de aprendizaje en `data/eval/learning_curve.png`; MAE y RMSE; métrica elegida RMSE: `data/eval/regression_eval/README.es.md`.
- [x] Causa del error y correcciones declaradas de antemano: `data/process/sales_root_cause.py`.
- [x] Reporte: **overfitting moderado**; acción propuesta: profundidad de los árboles 2 (mejora modesta). **No aplicada** al modelo entregado.
- [x] Prueba del orden cronológico en cada fold: `tests/pipelines/test_sales_cv_chronological_order.py`.
- [x] Pruebas (`uv run pytest tests/pipelines`: 255 pasan).
- [x] CI en cada Pull Request para la prueba del orden cronológico: `.github/workflows/sales-cv-chronological-order.yml`.
- [x] Commits, push y Pull Request a `main`.
- [x] Aprobado y fusionado (PR #42, 2026-12-02), después del #41.
- [ ] Decidir si se aplica la acción correctiva.

## Pronóstico de ventas (2026-11-26, rama `feature/sales-forecast-model`)

Briefing: [`BRIEFING_NEXOVA_SALES.md`](../BRIEFING_NEXOVA_SALES.md). Resultados y explicación: [`data/eval/sales_forecast/README.es.md`](../data/eval/sales_forecast/README.es.md).

- [x] Preparación de datos (columnas, vacíos tratados sin usar el futuro, split 8/2 años, escalado dentro del modelo): `data/process/sales_forecast.py`.
- [x] Random Forest elegido con validación temporal solo en 2016-2023 (empata en precisión con XGBoost; la elección se apoya en tamaño de datos, explicabilidad y ajuste): `data/process/sales_model.py`.
- [x] MSE, PSI, Gini y K² Score sobre 2024-2025, y gráfica con rango del 90 %: `sales_metrics.py`, `sales_evaluation.py`, `sales_range.py`, `sales_plot.py`.
- [x] Script `scripts/train_sales_forecast.py` y pruebas en `tests/pipelines/test_sales_forecast_*.py` (`uv run pytest tests/pipelines`: 132 pasan).
- [x] Entrega: commits, push y Pull Request a `main`.
- [x] Aprobado y fusionado (PR #41, 2026-12-02).
- [ ] Confirmar con el profesor qué métrica es el "K2 Score" (implementada la K² de D'Agostino-Pearson).
- Limitación conocida: el PSI del reparto por líneas de negocio no se puede medir (el dataset solo trae `consolidated`).

_Última actualización: 2026-09-11 (scaffolding + landing page de `uis/website/`; dashboard shell de `uis/backoffice/`; esqueleto de `services/api/`; fix de `validate-context-alignment` para apps multi-componente; entrega en `feature/agent-memory-bank`)._

## Qué existe hoy

### Documentación y contexto (completo)

- [x] `CONTEXT.md` reemplazado con el briefing real de Nexova (Hito 1: sitio web público).
- [x] `company-choice.md` con la elección de empresa y departamentos del estudiante.
- [x] `AGENTS.md` / `AGENTS.es.md` en la raíz — contexto de repo completo para agentes de código (creado 2026-09-11).
- [x] `README.md` / `README.es.md` actualizados para enlazar `AGENTS.md` y quitar notas obsoletas.
- [x] `memory-bank/` (esta carpeta) con `projectbrief.md`, `techContext.md` y `progress.md`.
- [x] Banco de memoria persistente del agente (fuera del repo) documentando la asignación de empresa, la creación de `AGENTS.md` y los huecos de tooling.

### Código

- [x] `src/` — lógica de dominio de Nexova ya implementada en TypeScript: modelos (`src/types/models.ts`) y utilidades de validación/transformación/colecciones/búsqueda para candidatos y vacantes (`src/utils/*.ts`).
- [x] `packages/shared/` — paquete `@repo/shared-types` con `types/index.ts` (metadata mínima, sin implementación propia todavía más allá del `package.json`).
- [x] **`uis/website/`** — scaffolding a partir de la estructura del template de 4Geeks [`react-hello-webapp`](https://github.com/4GeeksAcademy/react-hello-webapp) (Vite + React + React Router + patrón de estado global), con Tailwind CSS 4 en lugar de Bootstrap. `package.json`/`vite.config.js`/`eslint.cjs` propios (autocontenido, no en workspace de la raíz). `npm run build` y `npm run lint` pasan limpio; verificado corriendo `npm run dev` y capturando screenshots (desktop + mobile) con Playwright.
- [x] **Landing page** (ruta `/`) construida con componentes reutilizables (`Hero`, `Services`/`ServiceCard`, `WhyNexova`/`StatCard`, `Contact`, `Header`, `Footer`) con el contenido y orden exactos de `CONTEXT.md`: Header (logo + nav Inicio/Servicios/Talento/Contacto, con menú móvil) → Hero (titular, subtítulo, CTA) → Servicios (3 columnas) → "Por qué Nexova" (2 columnas, texto literal incluida la mención "mercado latinoamericano") → Contacto → Footer (copyright literal "© 2025" + LinkedIn/Instagram).
- [x] **Marcado Schema.org** tipo `Organization` — bloque JSON-LD exacto de `CONTEXT.md` embebido tal cual en `index.html`.
- [x] Paleta de marca (`brand-*`/`accent-*`) definida vía `@theme` en `src/index.css` — placeholder razonable (indigo + acento ámbar), reemplazable si Carmen Ruiz da guías de marca reales.
- [x] Ruta `/talento` creada como stub (enlazada desde el CTA del Hero y desde el nav) para que la navegación no quede rota — el formulario real es el punto 4 más abajo.
- [x] **Formulario de talento** implementado con validación real, mensajes exactos de `CONTEXT.md`, mensaje de éxito y redirección visible para empresas — conectado al backend real vía `fetch` a `POST /talent` (ya no simula el envío; ver `services/api/` más abajo).
- [ ] Siguen sin existir `package.json`/`tsconfig`/`docker-compose.yml` en la raíz del monorepo (fuera de alcance de este paso).

### `uis/backoffice/` — fuera del alcance de Hito 1, adelantado por pedido explícito

- [x] Scaffolding con el mismo toolchain que `website` (Vite + React + React Router + Tailwind), autocontenido, puerto 3001. `npm run build`/`npm run lint` limpios, verificado con `npm run dev` + screenshot (desktop y mobile) por Playwright.
- [x] **Layout propio** (`src/pages/Layout.jsx` con `Sidebar` + `Topbar`), completamente separado del Layout de `website` (Header + Footer de marketing) — paleta Tailwind distinta (`ink-*` + acento esmeralda vs. `brand-*` + acento ámbar de website).
- [x] Ruta `/` con vista de entrada: mensaje de bienvenida + widget `CompanySnapshot` que muestra datos literales de `CONTEXT.md` (`src/data/company.js`: fundación, sedes, empleados, facturación, líneas de negocio, sectores de cliente) más lógica derivada real (`src/lib/companyStats.js`: años operando calculado desde `foundingYear`, formato de moneda) — visible en la interfaz, no en consola.
- [x] Sidebar con ítems deshabilitados ("Candidatos", "Vacantes", "Formación") marcados "Próx." para dejar visible la estructura futura del backoffice (ver `uis/README.md`) sin construirlos todavía.
- [ ] Todo lo demás (autenticación, CRUD de candidatos/vacantes, tickets, chatbot) sigue sin empezar — ver `company-choice.md` para la visión a mediano plazo.

### `services/api/` — backend centralizado (a pedido explícito, sigue fuera de Hito 1)

- [x] App FastAPI (`app/main.py`) con `GET /`, `GET /health` y `POST /talent`, estructura `app/routers/` lista para más routers de dominio (`candidates.py`, `vacancies.py`, …) — sigue la convención ya documentada en `AGENTS.md`/`README.md` ("un backend centralizado, routers por dominio, no microservicios").
- [x] **`POST /talent`** (`app/routers/talent.py`) — endpoint real de registro de talento con validación Pydantic (`EmailStr`, teléfono con código de país, años de experiencia 0-50, LinkedIn opcional con URL válida, comentarios ≤500 caracteres, consentimiento obligatorio) y mensajes de error en español.
- [x] `CORSMiddleware` en `app/main.py` habilitando `http://localhost:3000` / `http://127.0.0.1:3000` (origen de `uis/website` en dev) para `GET`/`POST`.
- [x] Tests (`tests/test_talent_router.py`, `pytest` + `TestClient`) cubriendo el caso de éxito y el preflight CORS — verificados corriendo de verdad (`pytest`: 2 passed).
- [x] Autocontenido (`requirements.txt` propio, incluye `pydantic[email]`), sin tooling de Python compartido en la raíz — mismo patrón que `uis/website` y `uis/backoffice`.
- [ ] Los datos recibidos no se persisten todavía (no hay base de datos) — el endpoint valida y responde, pero no guarda el registro en ningún sitio.

### `skills/validate-context-alignment/` — corregido para apps multi-componente (React SPA)

- [x] **Bug real encontrado y corregido**: la skill asumía un sitio de un solo archivo HTML estático; contra la SPA de React real de `uis/website` reportaba 51 falsos "faltantes" (Header, Hero, Servicios, etc. — todo ya construido). Causas: (1) texto partido por tags inline (`<strong>...</strong> resto`), (2) `&copy;` sin decodificar, (3) saltos de línea del código fuente que JSX colapsa al renderizar.
- [x] Fix sin nuevas dependencias (`html.unescape`, stdlib): nueva función `_prose_text` (quita tags, decodifica entidades, colapsa espacios) aplicada a todo excepto al bloque Schema.org; nuevo flag `--combine` para tratar varios archivos/directorios como una sola página.
- [x] Verificado que no rompió los criterios de aceptación existentes (`sample_pass.html`/`sample_fail.html` dan exactamente el mismo resultado) y que, corriendo `--combine uis/website/index.html uis/website/src`, ahora solo reporta como faltante lo que de verdad falta: el formulario de `/talento` (punto 4 de abajo) — nada más.
- [x] `SKILL.md` actualizado con el nuevo input, ejemplo de uso y 2 criterios de aceptación nuevos (8 y 9).

## Qué falta (Hito 1 — sitio web público)

1. ~~Elegir y montar el toolchain de `uis/website/`~~ — hecho (Vite + React + React Router + Tailwind, ver arriba).
2. ~~Landing page con las secciones exactas de `CONTEXT.md`~~ — hecho.
3. ~~Marcado Schema.org~~ — hecho.
4. ~~Formulario de registro de talento~~ — hecho: los 11 campos, tipos, validaciones y mensajes de error exactos de `CONTEXT.md` (nombre, email, teléfono, país, años de experiencia, sector, inglés, disponibilidad, LinkedIn opcional, comentarios ≤500 caracteres con contador, checkbox de consentimiento obligatorio), conectado a `POST /talent` en `services/api/`.
5. ~~Mensaje de éxito al enviar~~ — hecho (envío real, no simulado) y **mensaje de redirección** para empresas que buscan contratar servicios (no candidatos) — hecho.
6. **Accesibilidad + SEO** con una revisión dedicada (lo hecho hasta ahora es responsive verificado visualmente en desktop/mobile, pero no una auditoría de accesibilidad/SEO formal).
7. **Decisión de idioma**: idioma base fijado como español (todo el contenido implementado está en español, como `CONTEXT.md`); sigue pendiente decidir si se añade inglés como mejora.
8. ~~Documentar la nueva app con su propio README~~ — hecho (`uis/website/README.md` + `README.es.md`).

## Próximos pasos inmediatos (en orden sugerido)

1. Pasar una revisión de accesibilidad/SEO dedicada (contraste, labels de formulario, orden de encabezados, `lang`, meta tags) antes de dar el Hito 1 por terminado.
2. Decidir si se añade inglés como segundo idioma.
3. Actualizar este `progress.md` (marcar casillas, mover "próximos pasos" hacia adelante) al cerrar cada paso — no dejar que quede desactualizado.

## Fuera de alcance del Hito 1 (pero en el radar)

- Persistencia real de los registros de talento (base de datos) — hoy `POST /talent` valida y responde pero no guarda nada.
- El "Agente Inteligente de Selección y Soporte" descrito en `company-choice.md` — pertenece a hitos posteriores (Agentes/RAG/Backend), pero el modelado de `Candidate`/`Vacancy` en `src/` debería mantenerse compatible con esa visión.
- Resolver los huecos de tooling de raíz (`package.json`, `docker-compose.yml`) más allá de lo estrictamente necesario para `uis/website/`.
