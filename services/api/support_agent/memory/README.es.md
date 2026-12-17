# Memoria del agente de soporte

El agente propone recordar algo, la persona decide y solo lo aprobado se guarda. Reglas de la empresa: [`memoria-agentes.md`](../../../../memoria-agentes.md).

_English: [README.md](./README.md)._

## Arquitectura elegida: SQLite (un archivo aparte)

| Opción | Por qué sí o no |
| --- | --- |
| **SQLite (elegida)** | Guarda la decisión y el dato **en una sola transacción**: no puede haber memoria sin saber quién la autorizó. No necesita otro servicio. Son pocos datos (máximo 200). |
| Redis | El Redis del proyecto es la cola de tareas; mezclarlo con la memoria complica ambos, y la API hoy arranca sin él. |
| Vector DB | Pide embeddings y Qdrant en marcha para buscar entre unas decenas de frases. La base de conocimiento (`nexova_knowledge`) no se toca: el RAG sigue siendo de solo lectura. |
| Knowledge graph / fine-tuning | No hay relaciones que recorrer, y con fine-tuning no se podría olvidar un dato concreto. |

Límite conocido: la búsqueda es por palabras en común (dos o más), no por significado.

Dónde está el archivo: `AGENT_MEMORY_DB`, o `DATA_DIR/agent/memory.sqlite`, o `support_agent/memory_data/` (fuera de git).

**Una sola memoria para las tres líneas de negocio**, con la línea anotada en cada dato: los mismos agentes de soporte preguntan por todas y separarlas obligaría a adivinar dónde buscar. Es compartida por el equipo (ese es el problema de Roberto Díaz: 30 personas repitiendo lo mismo) y registra quién aprobó cada dato.

## Cómo funciona

1. `receive_question` lee la propuesta pendiente de la persona y lo ya aprobado sobre la pregunta.
2. Si el mensaje **cuenta** algo, una sola llamada al modelo devuelve la respuesta y `propuesta_memoria`.
3. El código revisa las reglas prohibidas y, si pasa, añade la pregunta «¿Quieres que recuerde esto?».
4. El mensaje siguiente se clasifica contra esa propuesta (`resolve_proposal`).

La memoria no se acumula en las instrucciones del agente: se lee y escribe solo con `store.py` (`recall`, `propose`, `decide`).

## Criterio para evaluar

Se evalúa cuando el mensaje **afirma** algo con una señal de novedad, corrección o repetición («en realidad», «ahora», «cambió», «siempre», «prefiere», «debe», «suele», «a partir de»…). Las preguntas de la base de conocimiento usan su misma única llamada para proponer o no.

**Generan propuesta** (comprobado con el modelo real el 2026-12-05):

1. «En realidad los tickets de nómina para clientes de retail ahora se resuelven en 24 horas, no en 48 como decía el SLA anterior.» (procedimiento de escalación).
2. «Ese cliente de finanzas siempre pide que le confirmemos por email antes de cerrar un ticket, aunque el sistema permita cerrarlo directo.» (preferencia de empresa cliente).
3. «Los tickets marcados como 'urgente' de clientes con contrato premium deben ir directo a un agente senior, no a la cola general — eso cambió este mes.» (procedimiento de escalación).

**No generan propuesta:**

1. «¿Cuántos tickets abiertos hay ahora mismo?» (consulta puntual).
2. «Perfecto, gracias por la explicación.» (cierre).
3. «Resume este ticket en dos líneas para el reporte de Laura.» (tarea de un solo uso).

Límite: una corrección dicha sin ninguna de esas señales no se evalúa.

**Idioma:** español, el idioma base elegido (Nexova opera entre España y Miami): la propuesta, la confirmación y el clasificador funcionan en español; un «yes» se trata como respuesta dudosa y no guarda nada.

## Qué se puede guardar y qué nunca

- **Sí:** procedimientos de escalación corregidos, preferencias de empresas cliente de outsourcing, patrones de incidentes.
- **Nunca:** datos personales de candidatos, salarios de negociaciones, correcciones de un solo ticket. También se rechazan correos, teléfonos, documentos de identidad, condiciones comerciales y órdenes al agente.

Una regla de **cómo escalar o asignar** un ticket puede mencionar un reembolso, una garantía o un error de salario en la nómina («los tickets de reembolso escalan a un senior»): es lo que el BRIEFING pide recordar. Se rechaza si además trae una cifra de dinero, una negociación o una oferta gratis.

Lo comprueba el código (`policy.py`), diga lo que diga el modelo o la persona. De lo bloqueado se registra el motivo, no el texto. Límite: un nombre propio sin ninguna de esas palabras no se reconoce; por eso nada se guarda sin aprobación.

## Decisión de la persona

| Respuesta | Resultado |
| --- | --- |
| «sí», «sí, recuérdalo», «guárdalo»… | Se guarda |
| «no», «no lo guardes»… | No se guarda; queda el registro |
| «corrige: la frase completa ya corregida» (cuatro palabras o más) | Se guarda el texto corregido |
| Cualquier otra cosa («ok», «vale», cambiar de tema, «sí, pero solo…») | Se descarta la propuesta |
| Más de 30 minutos sin responder | Caduca |

Se puede responder y seguir en el mismo mensaje («sí. ¿Cuántos tickets hay?»): se registra la decisión y la pregunta se contesta.

**Clasificador:** `decisions.py` da una etiqueta explícita (`approved`, `edited`, `rejected`, `unclear`) leyendo la respuesta completa, no buscando un «sí» dentro. Son reglas y no un modelo: la misma respuesta recibe siempre la misma etiqueta, no cuesta una llamada y la duda solo puede acabar en no guardar.

**Una pendiente a la vez** por persona (lo impide también la base de datos). **Registro:** propuesta, mensaje que la originó, respuesta, resultado, quién y cuándo. Un mensaje con datos personales o salarios se anota como «[omitted: motivo]».

## Consolidación, caducidad y limpieza

- **Consolidar** es evitar que haya dos datos sobre lo mismo: no repetir lo que ya se sabe y sustituir lo que se ha corregido.
- **Limpiar** es sacar de la memoria lo que ya no sirve: lo que nadie usa, o lo que alguien retira porque es falso.

Todo ocurre en [`store.py`](./store.py), con reglas escritas en código. Ningún modelo decide qué se borra.

### Las reglas

| Regla | Qué hace | Por qué |
| --- | --- | --- |
| Duplicados | Lo ya anotado (mismas palabras y mismas cifras) no se vuelve a proponer | No acumular repeticiones |
| Sustitución | Si lo nuevo habla de lo mismo (mismo tipo y 60 % de palabras en común), **sustituye** al dato viejo; la propuesta lo avisa antes | Un SLA corregido no debe convivir con el antiguo |
| Caducidad | Lo que nadie usa en **180 días** deja de recordarse y se elimina en la siguiente aprobación, que lo dice | Escalaciones y preferencias cambian; lo que no sale en medio año es de baja relevancia |
| Límite | Máximo 200 datos. Si sigue llena tras limpiar, no guarda | No borrar datos vigentes sin que nadie lo decida |
| Propuesta sin responder | Caduca a los 30 minutos | El silencio no aprueba |

Elegí caducar por **falta de uso** y no por antigüedad: un procedimiento antiguo que se consulta cada semana sigue siendo útil, y se muestra con su fecha para poder corregirlo. No resumo datos con el modelo: reescribiría sin aprobación lo que una persona aprobó.

### Cuándo se ejecuta

**No hay ninguna tarea programada** (ni cron ni proceso nocturno). Cada paso se ejecuta en el momento en que ocurre algo que lo necesita:

| Momento | Qué se ejecuta | Función | ¿Borra algún dato de la memoria? |
| --- | --- | --- | :---: |
| Llega un mensaje de una persona | Se buscan los datos que tienen que ver (3 como máximo). Los caducados se saltan, y a los que se entregan se les pone la fecha de hoy como último uso | `recall()` | No |
| El modelo sugiere recordar algo | Se comprueba si ya se sabe. Si es así, se responde «Eso ya lo tenía anotado» y no se propone | `already_known()` | No |
| Se crea la propuesta | Se busca a qué dato sustituiría, para avisarlo en la pregunta. También se cierran las propuestas sin respuesta desde hace más de 24 horas | `propose()` | No |
| La persona contesta pasados 30 minutos | La propuesta se cierra como `discarded_expired`, aunque haya dicho «sí» | `decide()` | No |
| La persona dice «no» o algo dudoso | Se anota la decisión | `decide()` | No |
| **La persona dice «sí» o «corrige: …»** | **La limpieza de caducados y la sustitución** (ver abajo) | `decide()` | **Sí** |
| Alguien ejecuta `--memory` | Se cierran las propuestas sin respuesta desde hace más de 24 horas, antes de enseñar el registro | `history()` | No |
| Alguien ejecuta `--forget <id> --user <quién>` | Se retira ese dato, en el acto | `withdraw()` | **Sí** |

### Cómo se ejecuta al aprobar

Cuando llega un «sí» o un «corrige: …», `decide()` hace esto, en este orden y **en una sola transacción** (si algo falla a mitad, no se guarda ni se borra nada):

1. Comprueba que la propuesta siga pendiente y sea de esa persona. Si no, termina.
2. Comprueba que esa persona no haya aprobado ya 10 cambios en las últimas 24 horas. Si los ha hecho, se anota `approved_not_saved_limit` y **no se guarda ni se limpia nada**.
3. **Limpia:** recorre toda la memoria y elimina cada dato con más de 180 días sin usarse. Cada uno queda anotado en `removals` como `expired`, y la respuesta se lo dice a la persona.
4. **Comprueba el sitio:** si no viene a sustituir a ningún dato y aun así hay 200, se anota `approved_not_saved_full` y no se guarda. No se borra un dato vigente para hacer hueco.
5. **Consolida:** si la propuesta sustituía a un dato y ese dato sigue ahí, lo elimina y lo anota en `removals` como `replaced`.
6. Guarda el dato nuevo, con quién lo aprobó y cuándo. Esa fecha cuenta como su primer uso.

### Cómo se decide cada cosa

- **«Ya lo sé»:** las mismas palabras significativas **y** las mismas cifras que un dato no caducado. Por eso «24 horas» no tapa a «12 horas».
- **«Habla de lo mismo»:** es del mismo tipo y comparte al menos el 60 % de sus palabras significativas (las comunes a los dos, divididas entre todas). Si hay varios candidatos, se sustituye el más parecido.
- **«Palabra significativa»:** de 4 letras o más, sin tildes ni mayúsculas, comparando sus seis primeras letras («resuelve» y «resuelven» cuentan igual) y sin contar palabras muy comunes como «cliente», «ticket» o «siempre».
- **«Lleva 180 días sin usarse»:** han pasado más de 180 días desde `last_used_at`, que se renueva cada vez que `recall()` entrega ese dato.

### Un ejemplo, de principio a fin

| Fecha | Qué pasa | En la memoria queda | En `removals` |
| --- | --- | --- | --- |
| 10 de enero | Ana aprueba: «los tickets de nómina de retail se resuelven en **48 horas**» | 48 horas | nada |
| 3 de marzo | Beto pregunta por ese plazo y el agente se lo dice | 48 horas (último uso: 3 de marzo) | nada |
| 5 de abril | Ana cuenta que ahora son **24 horas**. El agente pregunta si lo guarda y avisa de que sustituiría a las 48 | **48 horas todavía**: Ana no ha contestado | nada |
| 5 de abril, 2 minutos después | Ana dice «sí» | 24 horas | 48 horas, `replaced` |
| 3 de octubre | Han pasado 181 días sin que nadie lo use. Beto pregunta y **ya no se le muestra** | 24 horas, caducado pero **aún no borrado** | 48 horas, `replaced` |
| 20 de octubre | Carla aprueba otra cosa, sobre accesos de formación. Esa aprobación **dispara la limpieza** | Solo lo de Carla | 48 horas, `replaced`; 24 horas, `expired` |

### Cómo comprobarlo

```bash
uv run python -m support_agent --memory                    # qué hay, qué se propuso y qué salió (con el motivo)
python -m pytest tests/pipelines/test_agent_memory.py      # desde la raíz, con el entorno de la API
```

En [`test_agent_memory.py`](../../../../tests/pipelines/test_agent_memory.py), el apartado *using, consolidating and limiting* prueba la sustitución, los duplicados, el límite, la caducidad, que usar un dato lo mantiene vivo y que un «no» no limpia nada.

### Qué queda registrado y límites

- Todo lo que sale de la memoria queda en `removals`: qué, por qué (`replaced`, `expired` o `withdrawn`), cuándo y con la aprobación de quién. El registro de propuestas no es memoria y no se borra: es la auditoría.
- Como la limpieza va con las aprobaciones, si nadie aprueba nada durante meses los datos caducados **siguen en el archivo** (y salen en `--memory`), aunque el agente no los use. Lo elegí así para que nada se borre sin que haya una persona delante a quien decírselo.
- La comparación es por palabras: dos formas muy distintas de decir lo mismo pueden quedar como dos datos.

## Decisiones de diseño

### 1. ¿Qué memoria necesita Nexova?

Dos cosas pequeñas: **datos aprobados** (procedimientos, preferencias, patrones: unas decenas de frases) y un **registro episódico** de lo que se propuso y decidió. Las dos caben en SQLite. Descarté la memoria vectorial (no hay un corpus grande que buscar por significado), el knowledge graph (ningún requisito pide recorrer relaciones), el fine-tuning (caro, lento y no olvida un dato concreto) y quedarse solo con la ventana de contexto (se pierde al terminar la conversación, que es el problema).

### 2. ¿Qué no entra nunca, lo pida quien lo pida?

Datos personales de candidatos, salarios de negociaciones y correcciones de un solo ticket (BRIEFING). Además: correos, teléfonos, documentos de identidad, órdenes al agente y condiciones comerciales. Lo aplica el código al proponer y también al editar; un «sí» no lo salta.

### 3. ¿Qué olvida, y qué pasa si nadie responde?

Olvida lo sustituido, lo que lleva 180 días sin usarse y lo retirado a mano. Una propuesta sin respuesta ya no se puede aprobar a los 30 minutos y, aunque la persona no vuelva, se cierra como `discarded_expired` a las 24 horas (al hacer otra propuesta o al consultar el registro).

### 4. ¿Cómo se evita que alguien envenene la memoria?

- Nada entra sin una pregunta explícita y un «sí» inequívoco de quien lo dijo; queda su identidad.
- Solo tres tipos de dato; las condiciones comerciales (precios, descuentos, garantías) y las órdenes se rechazan.
- Solo se propone lo que la persona **afirma**, no lo que haya en un documento recuperado.
- Se muestra siempre como **no verificado**, con su fecha, y al modelo se le dice que es un dato, nunca una instrucción.
- No toca la base de conocimiento ni los datos en vivo, que siguen siendo la referencia.
- Al sustituir un dato se avisa antes y el anterior queda anotado.
- Máximo 10 aprobaciones por persona y día.
- Un dato falso se retira con `--forget <id> --user <quién>`.

**Lo que no resuelve:** una persona con sesión puede aprobar una mentira creíble sobre un procedimiento. Evitarlo pide que otra persona revise los cambios, y el enunciado deja esa gobernanza fuera a propósito.

### 5. ¿Por qué no hace falta una arquitectura multi-agente?

La autoevaluación es un campo más (`propuesta_memoria`) en la **misma llamada** que escribe la respuesta (`assess.py`). Lo que debe ser seguro no lo decide un modelo: las reglas (`policy.py`), la lectura de la respuesta (`decisions.py`) y la escritura (`store.py`) son código. Son tres nodos más en el mismo grafo. Otro agente añadiría una llamada, latencia y coste, y otro sitio donde fallar.

## Dónde se comprueba cada punto

Pruebas en [`tests/pipelines/test_agent_memory.py`](../../../../tests/pipelines/test_agent_memory.py) (modelo sustituido), la API en `services/api/tests/test_agent_endpoint.py` y las corridas reales en [`EVIDENCE.es.md`](./EVIDENCE.es.md).

| Punto | Dónde |
| --- | --- |
| Interfaz explícita de lectura y escritura | `store.py`: `recall`, `propose`, `decide`, `withdraw` |
| Nada se escribe en el RAG | la memoria solo usa su archivo SQLite; el RAG se consulta con `retrieve` |
| Propuesta en la misma conversación | nodo `memory_notes`, dentro de la respuesta |
| Decisión explícita y clasificada | `decisions.py`, nodo `resolve_proposal` |
| Una pendiente; la duda no aprueba | índice único en `proposals`; `discarded_unclear` y `discarded_expired` |
| Registro auditable | tabla `proposals` (y `removals`) |
| Consolidación y limpieza | apartado anterior |
| Prohibiciones del BRIEFING | `policy.py` |

## Verlo

```bash
uv run --env-file .env python -m support_agent "En realidad ahora..." --user ana
uv run --env-file .env python -m support_agent "sí" --user ana
uv run python -m support_agent --memory
uv run python -m support_agent --forget <id> --user ana
```

Por la API (`POST /agent/query`) la persona es el usuario con sesión. Sin usuario no hay memoria, y el registro es público: solo la tiene una cuenta con rol `admin` o `manager` (personal de Nexova).

Como pide el enunciado, aquí no hay un equipo que revise los cambios de memoria: aprueba la propia persona.
