> **Nota:** documento del Hito 1. Describe el proyecto tal como era entonces; el código actual de `main` ha cambiado y es la referencia.

# Tech Context — Nexova

## Añadido el 2026-12-09: recepción de RFPs

- Dependencias nuevas en `services/api`: `langgraph`, `markitdown[pdf]`, `py-readability-metrics` (necesita los datos `punkt_tab` de nltk).
- El proyecto `uv` de la raíz tiene `pydantic` en su grupo de desarrollo para ejecutar las pruebas de RFP de `tests/pipelines/`.
- El grafo y las tablas viven en `data/pipelines/rfp_intake/`; `services/api/rfp/` solo es HTTP. Las tablas usan la base del inventario (`DATABASE_URL`) con metadatos propios.
- El análisis corre como tarea en segundo plano del proceso de la API (sin Celery ni Redis).
- Modelo: `LLM_BASE_URL`, `LLM_API_KEY`, `GENERATION_MODEL_ID`.

## Añadido el 2026-11-28: Qdrant para la base de conocimiento (RAG)

Servicio `qdrant` en `docker-compose.yml` (imagen `qdrant/qdrant:v1.20.2`, misma versión menor que `qdrant-client`), con autorización explícita del desarrollador. Sin contraseña: publicado solo en `127.0.0.1:6333`, datos en el volumen `qdrant-data`, telemetría desactivada. La API recibe `QDRANT_URL` y no depende de él para arrancar. Detalles: [`services/README.es.md`](../services/README.es.md). Modelos de embeddings y de generación: los de 4Geeks, como dos IDs separados, por una API compatible con OpenAI en `https://llm.4geeks.ai/v1` (límite observado: 40 peticiones por minuto). IDs, dimensión (1024) y umbral (0.20): [`docs/rag/rag-design.es.md`](../docs/rag/rag-design.es.md).

## Añadido el 2026-11-27: primera comprobación en CI (GitHub Actions)

`.github/workflows/sales-cv-chronological-order.yml` (añadido con autorización explícita del desarrollador): en cada Pull Request hacia `main` instala las versiones de `uv.lock` y ejecuta `tests/pipelines/test_sales_cv_chronological_order.py`. Solo tiene permiso de lectura del código; no usa secretos ni despliega. No ejecuta el resto de las pruebas.

## Añadido el 2026-11-26: proyecto `uv` en la raíz (pronóstico de ventas)

`pyproject.toml`, `uv.lock` y `.python-version` (3.12) en la raíz: son las dependencias del pronóstico de ventas (`scikit-learn`, `xgboost`, `pandas`, `matplotlib`, `scipy`; `pytest` en desarrollo). Se gestionan solo con `uv` (`uv add`, `uv run`). `services/api` conserva su propio entorno. En el entorno de la raíz no están las librerías del pipeline semanal: `tests/pipelines/conftest.py` no carga allí sus pruebas y lo avisa.

## Estructura del monorepo (por capa, no por hito)

Plantilla de 4Geeks Academy organizada por responsabilidad de equipo, no por número de hito — el trabajo de un hito puede tocar varias carpetas a la vez. Ver [`AGENTS.md`](../AGENTS.md) para el mapa completo y el árbol de decisión "¿dónde pongo esto?".

| Capa | Carpeta | Estado actual |
| --- | --- | --- |
| Interfaces de usuario | `uis/` | `uis/website/` con la landing del Hito 1 (falta el formulario de `/talento`); `uis/backoffice/` con el shell del dashboard (fuera de Hito 1) — mismo toolchain (Vite + React + React Router + Tailwind), layouts y temas Tailwind independientes entre sí |
| Backend centralizado | `services/` | `services/api/` con el esqueleto de FastAPI (solo `/health`); routers de dominio (candidatos, vacantes, talento) todavía no existen |
| Datos | `data/{raw,pipelines,process,eval}/` | Vacía (solo READMEs) |
| Agentes de IA | `agents/` | Solo `_template/` (incluye `agent.py` + esqueleto de tests) |
| Skills reutilizables | `skills/` | Solo `skills/data-analysis/` de ejemplo |
| Servidores MCP | `mcps/` | `mcps/company-tools-mcp/` (incidencias e inventario con OAuth) |
| Automatización | `workflows/` | Vacía (solo README) |
| Librerías compartidas | `packages/` | `packages/shared/` con `package.json` (`@repo/shared-types`) y `types/index.ts`, pero sin runner de workspace en la raíz que lo conecte a nada |
| Recursos sueltos | `shared/` | Vacía (solo README) |
| **Lógica de dominio ya escrita** | `src/` | **Código real en TypeScript**, no listado en README hasta que se documentó en `AGENTS.md`: `src/types/models.ts` (modelos de `Candidate`/`Vacancy`) y `src/utils/{validations,transformations,collections,search}.ts` — reglas de negocio de candidatos y vacantes de Nexova |

## Stack elegido / impuesto por el stakeholder (Hito 1)

- **Tailwind CSS** para el diseño del sitio y del formulario — pedido explícito de Carmen Ruiz en `CONTEXT.md`.
- Validaciones de formulario deben implementarse y funcionar de verdad (no solo visual) — email, teléfono con código de país, rango de años de experiencia, URL de LinkedIn opcional, contador de caracteres en comentarios, checkbox de consentimiento obligatorio.
- Responsive, accesible, optimizado para SEO, con marcado Schema.org `Organization` (bloque JSON-LD exacto está en `CONTEXT.md`).
- Idioma base a elegir por quien implemente (español es el idioma de todo el contenido de negocio en `CONTEXT.md`); segundo idioma opcional y nunca a costa de reducir calidad del idioma base.

## Restricciones exactas de contenido y validación (transcritas de `CONTEXT.md`)

Estos datos son literales del briefing — no una paráfrasis — porque el criterio de aceptación del Hito 1 exige los mensajes y campos **exactos**, no equivalentes razonables. La skill [`validate-context-alignment`](../skills/validate-context-alignment/SKILL.md) verifica esto automáticamente parseando `CONTEXT.md` en vivo; esta tabla es para lectura humana rápida.

### Campos del formulario de registro de talento (11, todos definidos en `CONTEXT.md`)

| Campo | Tipo | Validación | Obligatorio | Mensaje de error exacto |
| --- | --- | --- | --- | --- |
| Nombre completo | text | Mínimo 2 palabras | Sí | "El nombre debe contener al menos nombre y apellido" |
| Email | email | Formato válido (`@` + dominio) | Sí | "Ingresa un email válido (ejemplo: nombre@empresa.com)" |
| Teléfono | tel | `+[código país] [número]` (ej. +34 612 345 678) | Sí | "El teléfono debe incluir código de país (ejemplo: +34 612 345 678)" |
| País de residencia | select | España / Estados Unidos / Otro | Sí | "Selecciona tu país de residencia" |
| Años de experiencia | number | Entre 0 y 50 | Sí | "Los años de experiencia deben estar entre 0 y 50" |
| Sector de interés | select | Tecnología / Retail / Servicios Financieros / Consultoría / Otro | Sí | "Selecciona el sector de tu interés" |
| Nivel de inglés | select | Básico / Intermedio / Avanzado / Nativo | Sí | "Indica tu nivel de inglés" |
| Disponibilidad | radio | Inmediata / 1 mes / 2-3 meses / Solo explorando | Sí | "Selecciona tu disponibilidad" |
| LinkedIn (URL del perfil) | url | Debe empezar con `http://` o `https://` si se llena | No | "Si incluyes LinkedIn, debe ser una URL válida" |
| Comentarios adicionales | textarea | Máximo 500 caracteres, con contador visible | No | "Los comentarios no pueden exceder 500 caracteres (quedan X)" — el "X" es dinámico |
| Acepto política de datos | checkbox | Debe estar marcado | Sí | "Debes aceptar la política de tratamiento de datos para continuar" |

### Otros textos literales obligatorios

- **Mensaje de éxito** (3 líneas exactas, ver `CONTEXT.md` § "Mensaje de éxito"): "¡Gracias por tu interés en Nexova!" + párrafo de seguimiento + invitación a seguir en LinkedIn.
- **Restricción de audiencia**: el formulario es para candidatos, no para empresas que buscan contratar. Si aplica, mostrar: "¿Eres una empresa buscando talento? Escríbenos a contacto@nexova.com".
- **Contacto**: `contacto@nexova.com`, Valencia `+34 960 123 456`, Miami `+1 305 555 0191`.
- **Schema.org**: bloque JSON-LD `Organization` exacto en `CONTEXT.md` § "Schema.org markup requerido" (nombre, fundación 2011, direcciones Valencia/Miami, teléfono `+34-960-123-456`, redes sociales) — se embebe tal cual, sin modificar claves ni valores.

### Inconsistencia detectada en el briefing (marcar, no "corregir" sin confirmación)

La sección "Por qué Nexova" de `CONTEXT.md` dice **"12 años de experiencia en el mercado latinoamericano"**, pero la sección "Tu empresa" dice que Nexova opera en **Valencia (España) y Miami (Florida)**, no en Latinoamérica, y que fue fundada en **2011** (≈15 años a 2026, no 12). Esto es una posible inconsistencia del propio brief, no un error de este repo. Por la regla de rutas restringidas de `AGENTS.md`, `CONTEXT.md` no se edita sin confirmación explícita del desarrollador — así que el texto se implementa tal cual está escrito, y esta discrepancia queda documentada aquí para que quien lo lea decida si vale la pena preguntarle a "Carmen Ruiz" (o al instructor) antes de publicar.

## Decisiones de arquitectura tomadas hasta ahora

1. **Backend centralizado, no microservicios**: un solo FastAPI en `services/` con routers por dominio; evitar dividir en servicios separados salvo que un worker en background lo justifique.
2. **AGENTS.md como contexto de agente de primer nivel**: se creó `AGENTS.md` / `AGENTS.es.md` en la raíz (2026-09-11) para que cualquier agente de código (Claude Code, Cursor, etc.) tenga de entrada el mapa de carpetas, las convenciones y el puntero a `CONTEXT.md`, en vez de tener que redescubrirlo cada sesión. Se prefirió esto sobre solo ajustar permisos de `.claude/settings.json`.
3. **Convención de documentación bilingüe**: docs principales en inglés (`README.md`, `AGENTS.md`) con hermano `*.es.md` en español; mantener ambos sincronizados al editar cualquiera. (El contenido específico de negocio — `CONTEXT.md`, `company-choice.md` — está solo en español porque así se recibió el briefing.)
4. **`src/` se trata como el código vigente del hito de Programación**: cualquier lógica nueva de scoring de candidatos, filtros de vacantes, etc. debe mantenerse consistente con `src/types/models.ts` en vez de redefinir modelos paralelos.
5. **Herramientas de la empresa por MCP** (2026-12-04): `mcps/company-tools-mcp` (proyecto `uv` propio: FastMCP exige Python 3.11) es un resource server OAuth con MCP Auth, Streamable HTTP, que usa la API por HTTP con su propia cuenta. El agente de soporte llega a los tickets solo a través de él (`langchain-mcp-adapters`); el inventario del agente sigue en proceso.

## Restricciones técnicas / huecos de tooling (importante antes de programar)

- **No existe `package.json`, `tsconfig.json`, lockfile ni `docker-compose.yml` en la raíz del repo**, pese a que `README.md` documenta `docker-compose.yml` como perteneciente a la raíz. Hay que crearlos explícitamente al empezar a implementar — no asumir que ya están.
- `packages/shared/package.json` existe pero no está enganchado a ningún workspace runner todavía.
- `src/` no tiene build ni test runner propio (sin `package.json`/`tsconfig` local) — antes de reusarlo desde `uis/website` o `services/api`, decidir cómo se importa (¿se mueve a `packages/shared`? ¿se le da su propio `package.json`? ¿se referencia por path relativo desde una app con su propio tsconfig?).
- Ningún workspace de npm/pnpm está configurado — si se elige monorepo con workspaces, hay que definirlo desde cero.

## Decisión técnica tomada: stack de `uis/website/`

Resuelta el 2026-09-11, confirmada con el usuario: se siguió la estructura del template de 4Geeks [`react-hello-webapp`](https://github.com/4GeeksAcademy/react-hello-webapp) (Vite + React + React Router + patrón de estado global con `useReducer`/Context), reemplazando Bootstrap por Tailwind CSS 4 (`@tailwindcss/vite`) por el requisito explícito del stakeholder. Se subió Vite de la v4 del template a la v5 porque `@tailwindcss/vite` exige Vite ^5. El toolchain vive de forma autocontenida en `uis/website/` (su propio `package.json`/`node_modules`), sin workspace de npm en la raíz — ese wiring con `packages/shared` y `src/` sigue sin resolverse y no bloquea el Hito 1. Detalle completo en `uis/website/README.md`.

## Memoria del agente (2026-12-05)

- SQLite propio (`AGENT_MEMORY_DB`, o `DATA_DIR/agent/memory.sqlite`, o `support_agent/memory_data/`), aparte del RAG, que sigue de solo lectura. Sin dependencias nuevas.
- Una sola llamada al modelo da la respuesta y `propuesta_memoria`; las reglas, la lectura de la decisión y la escritura son código. Justificación: `services/api/support_agent/memory/README.es.md`.
- Solo hay memoria con usuario identificado.

## Guardrails del agente (2026-12-06)

- Cuatro capas independientes (mensaje, datos, documentos, respuesta); ninguna confía en que el modelo obedezca. Nodos `guard_input`, `chat_reply` y `guard_output`, activos con una sesión iniciada: sin usuario el grafo no cambia. Personal de Nexova (el único con memoria) = rol `admin` o `manager` sin empresa vinculada; el registro es público, así que cualquier otra cuenta es un cliente. Detalle: `services/api/support_agent/guardrails/README.es.md`.
- La empresa del cliente sale de `accounts.sqlite` (junto a la memoria; `AGENT_ACCOUNTS_DB` para cambiarla), no del mensaje ni del modelo de usuarios (su forma guardada es un contrato). Sin empresa: no se muestra ningún ticket.
- El servidor MCP `company-tools-mcp` admite `client_company` en `list_incidents` (la API compara con «contiene»; el agente confirma la empresa exacta con `get_incident`). No se cambió el contrato de la API ni `packages/`.
- Documentos de ventas (tarifas, objeciones) no se recuperan para clientes; la memoria es solo del personal.
- CI: `.github/workflows/agent-guardrails.yml` (pull request a `main`) ejecuta desde `services/api` las pruebas deterministas del agente; sin secretos y con las URLs de bases de datos vacías.

## Próxima decisión técnica pendiente

Ninguna bloqueante para el Hito 1. A futuro: si se reutiliza `src/` o `packages/shared` desde `uis/website/`, decidir cómo se referencia (workspace de npm en la raíz vs. import relativo).
