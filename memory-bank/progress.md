> **Nota:** documento del Hito 1. Describe el proyecto tal como era entonces; el código actual de `main` ha cambiado y es la referencia.

# Progress — Nexova

## Redacción y evaluación de RFPs, parte 2 de 3 (2026-12-14, rama `feature/rfp-response-generation`)

Briefing: [`rfp-recepcion.md`](../rfp-recepcion.md). Documentación: [`data/pipelines/rfp_intake/README.es.md`](../data/pipelines/rfp_intake/README.es.md). La rama parte de `feature/rfp-intake`: fusionar antes ese PR.

- [x] Redactor por departamento a partir del traspaso de la parte 1 (sin releer el PDF) y tres evaluadores en paralelo (legibilidad, pertinencia, cumplimiento de la sección 5).
- [x] Ciclo redactor-evaluador con comentarios concretos y límite de 3 intentos; la sección que lo agota conserva el último borrador y su evaluación, queda `needs_human_review` y va en el traspaso a la parte 3.
- [x] Traspaso a la parte 3 (`rfp_draft_results`, `GET /rfp/tickets/{id}/draft-handoff`), ruta `POST /rfp/tickets/{id}/draft`, script `scripts/rfp_intake.py draft` y botón en el backoffice.
- [x] Pruebas con modelo guionizado: 48 de la API, 55 en `tests/pipelines` (reglas, redactores y evaluadores con su caso de fallo de cumplimiento), 1001 del backoffice.
- [x] (2026-12-15) Tres redactores separados (`writers/`), comprobación de los apartados del briefing 2.1 (`formato-seccion`) y del SLA presentado como negociable; las instrucciones nuevas se probaron después con el modelo real.
- [x] (2026-12-15) Prueba real de los redactores (15 peticiones): destapó experiencia inventada y una negación mal leída; corregidas. El redactor de selección no se volvió a ejecutar tras el último cambio de la regla de moneda.
- [x] (2026-12-15) Un borrador generado desde el backoffice contra Supabase (request-2), antes de esos cambios.
- [x] Prueba con el modelo real (26 peticiones, copias locales): request-1 y request-2; un fallo real corregido con el feedback; se añadió la regla de no inventar condiciones de la garantía.
- [x] `EvaluationResult` con la forma del enunciado (`readability`, `relevance`, `compliance`, `overall_pass`, `feedback_for_generator`); `pass` se escribe `passed`.
- [x] (2026-12-17) Revisión final: un segundo intento que falla conserva el borrador anterior, un reinicio justo al regenerar se marca, y la pantalla dice en qué va cada departamento.
- [x] Commit, push y Pull Request a `main` (incluye la parte 1: fusionar antes el PR #49).
- [x] El arreglo pedido en la revisión de la parte 1 (2026-12-17), aplicado también aquí: un análisis o un borrador que falla se muestra como «Fallido», y ya no se queda trabajando para siempre si su grafo no se puede cargar.
- [ ] Revisión del tech lead y merge (no fusionar antes).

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
- [ ] Revisión del tech lead y merge (no fusionar antes).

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
- [ ] Revisión y merge (fusionar antes el PR del pronóstico de ventas).
- [ ] Decidir si se aplica la acción correctiva.

## Pronóstico de ventas (2026-11-26, rama `feature/sales-forecast-model`)

Briefing: [`BRIEFING_NEXOVA_SALES.md`](../BRIEFING_NEXOVA_SALES.md). Resultados y explicación: [`data/eval/sales_forecast/README.es.md`](../data/eval/sales_forecast/README.es.md).

- [x] Preparación de datos (columnas, vacíos tratados sin usar el futuro, split 8/2 años, escalado dentro del modelo): `data/process/sales_forecast.py`.
- [x] Random Forest elegido con validación temporal solo en 2016-2023 (empata en precisión con XGBoost; la elección se apoya en tamaño de datos, explicabilidad y ajuste): `data/process/sales_model.py`.
- [x] MSE, PSI, Gini y K² Score sobre 2024-2025, y gráfica con rango del 90 %: `sales_metrics.py`, `sales_evaluation.py`, `sales_range.py`, `sales_plot.py`.
- [x] Script `scripts/train_sales_forecast.py` y pruebas en `tests/pipelines/test_sales_forecast_*.py` (`uv run pytest tests/pipelines`: 132 pasan).
- [x] Entrega: commits, push y Pull Request a `main`.
- [ ] Revisión del tech lead y merge (no fusionar antes).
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
