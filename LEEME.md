# ratifact (antes memoria-proyectos) — instalación

English: [README.md](README.md) (qué es, instalación, primer proyecto, /run-task, comandos, integraciones, upgrade).

Servidor MCP local (27 herramientas): comando `ratifact serve` (paquete instalable, sección 0). Proyectos registrados: `projects.json`.
Desde la v1 el contrato está en inglés: herramientas, parámetros, descripciones y respuestas
(`docs/v1-english-naming.md`). Pasos para usuarios existentes después de actualizar: `docs/upgrade-v1.md`.

**Objetivos del proyecto:** cada proyecto puede mantener hasta 5 objetivos activos y medibles en
`.project/objectives/` (`OBJ-NNN`), registrados con `add_objective` solo con las palabras literales del usuario y una
métrica concreta, y cerrados como `achieved` o `dropped` con `close_objective` (sin reapertura). Los objetivos activos
aparecen en `get_context` antes de los pendientes abiertos, y las tareas pueden vincularse a un objetivo activo con
`create_task(..., objective="OBJ-NNN")` (visible junto al Goal al leer la tarea con `read_document`).

Variables de entorno: `RATIFACT_CONFIG` (projects.json), `RATIFACT_LOG` (telemetría), `RATIFACT_BASE` (carpeta de
proyectos) y `RATIFACT_CLAUDE_CODE_TEMP` (carpeta temporal de Claude Code que revisa `ratifact doctor`; sin ella se resuelve en orden: `CLAUDE_CODE_TMPDIR` no vacía → `<valor>/claude-<uid>`; en Linux, `TMPDIR` no vacía → `<valor>/claude-<uid>`; si no, `/tmp/claude-<uid>`; doctor muestra la carpeta y la regla usada, y la ubicación sigue la documentación de Claude Code para macOS y Linux, Windows no está cubierto). Son las únicas variables que lee el servidor: cualquier `MEMORIA_PROYECTOS_*` residual se ignora con un aviso en stderr y la reporta `ratifact doctor`. Sin `RATIFACT_CONFIG`, la configuración es siempre `~/.config/ratifact/projects.json`.

## 0. Comando `ratifact` (instalación fija)

Plataformas soportadas: Linux, macOS y Windows a través de WSL (instalar ratifact dentro de WSL, con los repositorios en
el sistema de archivos de WSL, no en `/mnt/c`). Windows nativo todavía no está soportado: en Windows nativo `ratifact`
se detiene con un mensaje que apunta a WSL (`--help` y `--version` siguen funcionando).

El repositorio es un paquete instalable (`pyproject.toml`, MIT). `uv tool install ratifact` (desde PyPI) o
`uv tool install ~/Projects/.memoria-proyectos` (desde la copia local) instala una copia fija (no editable) y deja el
ejecutable `~/.local/bin/ratifact`; después de cada integración en main: `uv tool install --reinstall
~/Projects/.memoria-proyectos`, reiniciar los clientes y verificar con `ratifact doctor` (procedimiento completo en
"Desfase de versiones", más abajo). Los clientes se configuran con `ratifact install --apply` (sección 1).

| Subcomando | Qué hace |
|---|---|
| `ratifact serve` | Servidor MCP por stdio (lo que lanzan los clientes). |
| `ratifact install [--apply] [--client NOMBRE]` | Configura los clientes MCP que encuentra (Claude Desktop, Claude Code, Pi, Codex) y enlaza `/run-task` (sección 1). Sin `--apply` solo muestra el plan. |
| `ratifact report [--days N] [--project P] [--log RUTA]` | Resumen del uso (sección 7). |
| `ratifact doctor` | Solo lectura: versión y de dónde corre (instalación fija o copia de trabajo, con aviso), configuración usada y grafía de sus claves, por proyecto código, memoria (ruta, esquema, `.memorias/` viejo o `.ratifact/` nuevo, estado git) e integraciones detectadas, además de su `main_branch` y `size_baseline` configurados (por repositorio en los proyectos de varios repos) y si el archivo de línea base existe en la rama principal (solo informa: ni acción pendiente ni cambio del código de salida), su opción `premortem` si está definida, log, variables `MEMORIA_PROYECTOS_*` y acciones pendientes, el estado de cada cliente (configurado con ratifact / configuración vieja / sin configurar / no encontrado, mostrando su ruta de `RATIFACT_CONFIG` cuando está definida y solo el nombre de las demás variables, y señalando si el archivo de `RATIFACT_CONFIG` no existe), el build, si la fuente local es más nueva que la instalación, los procesos `ratifact serve` vivos y el espacio temporal de Claude Code (carpeta y regla que la eligió: `RATIFACT_CLAUDE_CODE_TEMP`, `CLAUDE_CODE_TMPDIR`, `TMPDIR` en Linux o `/tmp/claude-<uid>/`; si no existe, lo dice con la regla usada; los nombres de archivo que parecen volcados de datos o archivos env generan un aviso, los de certificados y claves solo se listan, el nombre es un indicio y nunca una garantía, y un recorrido cortado muestra los tamaños como "at least" y cuenta como aviso). Sale con 0 si no hay nada pendiente, 1 si hay acciones. Si no existe la configuración por defecto pero hay servidores corriendo con `RATIFACT_CONFIG`/`MEMORIA_PROYECTOS_CONFIG` o un `projects.json` junto al repositorio de origen, dice qué hacer con cada archivo encontrado: si está al día, usarlo con `export RATIFACT_CONFIG=<ruta>` y la misma variable en cada cliente; si es anterior, `RATIFACT_CONFIG=<ruta> ratifact upgrade`; si no se puede leer, el motivo. |
| `ratifact upgrade` | Paso explícito, con todos los clientes cerrados. Sin opciones solo muestra el plan; `--apply` lo ejecuta: migra a v2 las memorias v1, mueve `<base>/.memorias/<p>` a `<base>/.ratifact/<p>` (las rutas propias nunca se mueven), escribe `~/.config/ratifact/projects.json` con claves en inglés y renombra el viejo a `projects.json.bak-v1`, regenera las vistas y copia el log viejo. `RATIFACT_CONFIG` puede apuntar a un `projects.json` fuera de la ruta por defecto: si ya tiene claves en inglés y no queda ninguna memoria en `.memorias/`, `upgrade` no lo reescribe, mueve ni renombra (aunque exista el de la ruta por defecto) y `doctor` no pide nada sobre él; si es anterior, se escribe el de la ruta por defecto, se renombra el suyo y el plan y el resultado piden quitar `RATIFACT_CONFIG` de los clientes y de la terminal; en cambio, si ya existe un archivo en la ruta por defecto, `upgrade` aborta sin cambiar nada y pide unir los dos a mano. Si falta el de la ruta por defecto pero hay otro en uso (por un servidor en marcha o junto al código fuente), `install`, `doctor` y `upgrade` dicen qué hacer: si está al día, usarlo con `export RATIFACT_CONFIG=<ruta>` y definir la misma variable en cada cliente; si es anterior, revisar el plan con `RATIFACT_CONFIG=<ruta> ratifact upgrade`. Aborta si hay un servidor corriendo con esa configuración, un `.lock` tomado o una memoria con cambios sin commit (cabecera "Aborted — nothing was changed:", el plan y los motivos; código de salida 1); idempotente; si un paso falla, lo revierte. |
| `ratifact web [--port N]` | Bandeja local y de solo lectura en el navegador, en `http://127.0.0.1:<puerto>/` (puerto 8737 por defecto; `0` elige uno libre): decisiones propuestas, tareas en revisión (con la fecha en que empezaron a esperar revisión y los días transcurridos, según el historial git de la memoria, o `no data`) y pendientes en espera con la revisión vencida, de todos los proyectos de `projects.json`, leídos del disco en cada carga. Todas las páginas con datos tienen una barra lateral con Inbox, Open tasks (con el total), Flow y todos los proyectos registrados en orden alfabético, cada uno con el número de asuntos que esperan al usuario (decisiones propuestas, tareas en revisión y pendientes en espera vencidos; sin número si no hay ninguno y `not read` si el proyecto no se pudo leer); la página o el proyecto actual queda resaltado. La página principal muestra cuatro totales arriba y sus secciones en tarjetas de dos columnas (una sola columna en ventanas angostas), y lo vencido dice cuántos días lleva vencido; los colores son beige y gris con una variante oscura que sigue la configuración clara u oscura del dispositivo. Debajo de los tres grupos, la página principal lista las próximas acciones (pendientes abiertos accionables con su siguiente paso, hasta 3 por proyecto con el resto contado y enlazado, de id más alto a más bajo), los objetivos activos (métrica tal como está escrita y cuántas tareas vinculadas hay abiertas, `merged` y descartadas, nunca un porcentaje) y una fila por proyecto registrado con la fecha, los días transcurridos y el asunto del último commit de su memoria (`no data` sin git o sin commits). `/tasks` lista las tareas abiertas de todos los proyectos agrupadas por estado (`todo`, `in_progress`, `in_review`, `changes_requested`, `failed` y, aparte, cualquier otro estado) con desde cuándo está cada una en ese estado, las más antiguas primero; `/tasks?project=<nombre>` muestra un solo proyecto. `/flow` (30 días por defecto; `/flow?days=7`, `30` o `90`, cualquier otro valor devuelve 404) muestra arriba, debajo del selector de período, una tabla resumen compacta (una fila por proyecto registrado, incluidos los que no tienen tareas o no se pudieron leer, con sus tareas medidas, estado de mayor espera con su mediana, retrabajo con su base y trabajo en curso total, con el nombre enlazado a su bloque de detalle en la misma página) seguida de un bloque de detalle por proyecto registrado con el mismo cálculo y la misma regla de unidad y redondeo de `ratifact report`: tareas medidas y sin dato, mediana, promedio, cantidad y tareas en curso por estado, la marca informativa `longest wait` en el estado de cola con mayor mediana, el retrabajo siempre con su base (o `no data`, nunca `0 %`, con una nota visible que explica que el retrabajo depende del tamaño de las tareas), el trabajo en curso por estado y cuántos commits que tocan tareas o decisiones hubo después del último commit de `INDEX.md` en orden de historial (sin alarma ni umbral, o `never committed`); los proyectos sin tareas o sin tareas en el período lo indican y los que fallan al leerse muestran el motivo sin cifras ni ceros. El historial git leído de cada memoria se conserva en memoria dentro del proceso de `ratifact web` hasta que cambie su último commit (compartido entre `/`, `/tasks` y `/flow`, nunca guardado en disco), mientras que los archivos de tareas se leen del disco en cada carga. Cada fila enlaza a la ficha de su proyecto (`/p/<proyecto>`: INDEX.md, objetivos activos, tareas abiertas, pendientes abiertos, decisiones con las propuestas primero y el total de documentos) y a la página de su registro (`/p/<proyecto>/<id>`: el archivo completo, con su frontmatter, como texto sin interpretar el Markdown); desde la ficha se abre cualquier registro del proyecto. Desde la ficha se llega a `/d/<proyecto>`, que lista los documentos `.md` y `.txt` de `.project/docs/`, `docs/` y `<repo>/docs/` (en proyectos de varios repositorios) agrupados por carpeta, excluyendo ocultos dentro de `docs/`, ignorados por git, carpetas ignoradas de dependencias/compilación y todo enlace simbólico; `/d/<proyecto>/<ruta>` muestra el documento completo como texto con ajuste de línea (solo si está en esa lista, por coincidencia exacta). La bandeja y `/search` tienen un formulario GET (`/search?q=…`, 2 a 200 caracteres, sin JavaScript) que busca como frase literal sin distinguir mayúsculas ni acentos en todos los proyectos registrados: registros de cualquier estado (id, título y contenido), `INDEX.md` y esos documentos, hasta 20 filas por proyecto (primero id exacto, luego título o nombre de archivo y después contenido), nombrando los proyectos incompletos y contando los archivos omitidos por ilegibles o por superar 1 MB. Quedan fuera: el código fuente y cualquier archivo fuera de `docs/` y `.project/docs/`, otras extensiones (como `.pdf` o `.sql`), sesiones, vistas generadas (`DECISIONS.md`, `OPEN.md`), índices o cachés persistentes en disco y Markdown con formato. Escucha solo en 127.0.0.1, acepta solo GET y HEAD, nunca cambia una memoria, la configuración ni el código (tampoco migra memorias viejas: un proyecto que no puede leer aparece con el motivo) y no abre el navegador. Las decisiones se siguen aceptando en el cliente. La interfaz está en inglés. Ctrl+C lo detiene. |
| `ratifact --version` | Versión instalada. |

## 1. Clientes MCP: `ratifact install`
Una vez por equipo, con el comando instalado (sección 0):

```
ratifact install            # plan: qué clientes encontró y qué cambiaría; no toca nada
ratifact install --apply    # lo hace, con respaldo de cada archivo
```

Configura los clientes que encuentra: Claude Desktop (`~/.config/Claude/claude_desktop_config.json`; en macOS
`~/Library/Application Support/Claude/claude_desktop_config.json`), Claude Code (`claude mcp add --scope user` si existe
el comando `claude`; si no, `~/.claude.json`), Pi (`~/.pi/agent/mcp.json`) y Codex (`~/.codex/config.toml`). Cada uno
queda con el servidor `ratifact`, comando = ruta absoluta del ejecutable instalado y `args ["serve"]`. Una entrada nueva
se crea sin `env`; al reescribir una entrada existente (`ratifact` o `memoria-proyectos`) se conservan las variables de
entorno que el usuario definió (como `RATIFACT_CONFIG`), quitando solo las `MEMORIA_PROYECTOS_*` ignoradas (y sin
escribir `env` si no queda ninguna). Una entrada con el comando correcto, `args ["serve"]` y sin `MEMORIA_PROYECTOS_*`
ya está configurada, tenga o no `env`. Si `RATIFACT_CONFIG` en un cliente apunta a un archivo que no existe y
`~/.config/ratifact/projects.json` sí existe, `ratifact doctor` lo señala y `ratifact install --apply` quita esa
variable y lo dice; si ninguno existe, `install` no la toca y `doctor` avisa. `install` nunca copia `RATIFACT_CONFIG`
desde la terminal a los clientes: si está definida en la terminal y falta en un cliente encontrado, avisa con los pasos
para agregarla en ese cliente. Tanto `install` como `doctor` muestran por cliente la ruta de `RATIFACT_CONFIG` cuando
está definida y solo el nombre (nunca el valor) de las demás variables. El resto del archivo (otros MCP, preferencias)
queda idéntico. Antes de escribir guarda
`<archivo>.bak-ratifact-<fecha>` junto al archivo (los archivos dentro de un proyecto —`CLAUDE.md`, `AGENTS.md`,
`.claude/settings.json`— se respaldan en `~/.local/state/ratifact/backups/<fecha>/<ruta absoluta>`, nunca dentro del
repositorio; un archivo que no se reescribe no tiene respaldo), valida el resultado volviéndolo a parsear y reemplaza el original de forma atómica; un
archivo inválido (p. ej. una coma de más en el JSON) se informa y no se toca. Un cliente no instalado se informa y se
salta; `--client claude-desktop|claude-code|pi|codex` limita a uno. Un segundo `--apply` no cambia nada y lo dice.
La ejecución completa de `/run-task` (`$run-task` en Codex) está validada con Codex CLI; vea "Limitaciones conocidas en
Codex" (sección 14).

Además: reemplaza la entrada vieja `memoria-proyectos` (nunca quedan las dos), renombra los permisos de Claude Code
`mcp__memoria-proyectos__<herramienta>` → `mcp__ratifact__<herramienta>` (en `~/.claude/settings.json` y en el
`.claude/settings.json` de cada proyecto registrado; los nombres en español de v0 se traducen), mueve las tablas de
aprobación por herramienta de Codex a la clave nueva, reescribe el bloque generado de `CLAUDE.md`/`AGENTS.md` de los
proyectos registrados (solo ese texto exacto, con respaldo fuera del repositorio), enlaza `/run-task` (sección 12), crea
`~/.config/ratifact/projects.json` vacío si no hay ninguna configuración, informa las integraciones detectadas por
proyecto y cómo apagarlas (las integraciones se detectan en disco y, por defecto, quedan en automático: nunca se pregunta) y lista lo que no puede hacer solo (las aprobaciones de Claude
Desktop, sección 10). Reinicie los clientes después.

## Nota de versión
El servidor fija `mcp>=1.2,<2`. La serie 2.x de la librería `mcp` cambió la API y el servidor se desconecta al
arrancar. No quite ese límite sin comprobar el arranque y verificar con `ratifact doctor`.

## 2. Claude Code
Lo configura `ratifact install --apply` (sección 1): equivale a
`claude mcp add --scope user ratifact -- <home>/.local/bin/ratifact serve`.

## 3. Instrucciones del proyecto en claude.ai
El texto exacto (en inglés, con los nombres de herramientas v1) lo devuelve `project_instructions("<proyecto>")`:
péguelo tal cual en *Project instructions*. Empieza así:

> project: game
> At the start of every chat, call `get_context("game")` before answering; assume nothing that is not there.
> When we reach a decision, record it with `propose_decision` (it stays proposed). Only if I accept it explicitly, call `accept_decision` with my literal words in `user_quote`; the app will ask me to approve it.
> …

## 4. Agregar otro proyecto
En cualquier chat con el MCP conectado, pida: "registra el proyecto <nombre> con el código en <ruta>".
`register_project` lo agrega a `projects.json`, crea su memoria (por defecto en `~/Projects/.ratifact/<nombre>`,
con repo git propio) y devuelve las instrucciones exactas para pegar en el proyecto de Claude y en CLAUDE.md/AGENTS.md.
Para recuperar esas instrucciones de un proyecto existente: `project_instructions("<nombre>")`.
Recomendado: marcar `register_project` como "requiere aprobación" igual que `accept_decision`.

### Actualizar un proyecto ya registrado

`update_project(name, path="", tests="", repo="", redetect=False, integrations="", models="", delegation="", main_branch="", size_baseline="", premortem="")` corrige projects.json sin
editarlo a mano; reemplaza a la antigua `configurar_pruebas` (eliminada). Indique al menos uno de estos campos
(sin ninguno, la herramienta falla y no toca el archivo):
- `path`: nueva carpeta del código, cuando el proyecto se movió. Mismas validaciones que `register_project`
  (debe quedar dentro de la carpeta de proyectos, ser una carpeta existente, y no contener la memoria del
  proyecto, porque se commitearía y publicaría con el código; el mensaje de rechazo es distinto al del alta, porque aquí mover la memoria de un
  proyecto existente no está soportado). La respuesta indica la ruta vieja y la nueva. Si el proyecto es de
  varios repositorios y el comando de pruebas guardado queda con claves que ya no son repos bajo la ruta nueva, el
  cambio se aplica igual (no bloquea) pero la respuesta avisa cuáles quedaron huérfanas ("orphan tests") y sugiere
  `redetect=True`.
- `tests`: comando con que `/run-task` verifica el trabajo. En proyectos de varios repositorios, `repo`
  indica a cuál se aplica.
- `repo`: repositorio en proyectos de varios repositorios. Solo se admite solo (vuelve a detectar el comando de pruebas
  de ese repositorio) o con opciones por repositorio (`tests`, `redetect`, `main_branch`, `size_baseline`); combinarlo
  con cualquier opción de todo el proyecto (`path`, `integrations`, `models`, `delegation`, `premortem`) devuelve un
  error y no modifica nada.
- `redetect=True`: vuelve a detectar el comando a partir de los archivos del proyecto, en vez de darlo con
  `tests` (ambos a la vez son incompatibles). En un proyecto de un solo repositorio redetecta el comando
  completo; en uno de varios repositorios redetecta todos, o solo `repo` si se indica. Es la forma de
  recuperar el comportamiento que antes tenía `configurar_pruebas()` llamada sin argumentos.
- `integrations`: activa o apaga integraciones opcionales, p. ej. `"codegraph=off,gentle-ai=auto"` (valores
  `auto`|`off`; por defecto `auto`). Se guarda en `projects.json` bajo `"integraciones"` (solo las `off`). Un
  nombre o valor desconocido se rechaza listando los válidos. codegraph (`.codegraph/`) y gentle-ai (`.atl/`) se
  detectan en la carpeta del proyecto o en cualquiera de sus repos; engram no se detecta (solo guía condicional).
  Las activas aparecen en `get_context` (una línea + guía para planificar), en `create_task` (la línea) y
  en `update_task(..., "in_progress")` (guía para execute, verify y close); una apagada no aparece nunca.
- `models`: excepciones del proyecto a los modelos por rol, p. ej. `"explore=haiku,write=sonnet"` (roles
  `explore`, `write`, `verify`; el valor es el nombre de modelo del cliente, texto libre). `inherit` en un rol quita
  la excepción de ese rol, que vuelve a usar el global. Un rol desconocido o un valor vacío se rechazan listando los
  roles válidos. Se guarda en la entrada del proyecto en `projects.json` bajo `"models"`.
- `main_branch`: rama principal del repositorio en lugar de probar `main` y `master` (nombre de rama git válido, sin
  espacios ni `..`). En proyectos de varios repositorios se aplica al indicado en `repo`. `"inherit"` lo quita.
  También aceptado por `register_project` en proyectos de un solo repositorio.
- `size_baseline`: ruta relativa al repositorio del archivo de línea base del trinquete de tamaño (sin `..` ni
  comodines). En proyectos de varios repositorios se aplica a `repo`. `"inherit"` lo quita. También aceptado por
  `register_project` en proyectos de un solo repositorio.
- `premortem`: `on` u `off`, para todo el proyecto; `"inherit"` la quita (ver "Pre-mortem").

### Pre-mortem (opcional)

Un paso corto de planificación antes de `create_task`: el agente nombra qué podría hacer que la tarea vuelva con
correcciones, se lo pregunta a usted, convierte cada causa en un criterio de aceptación o en un punto fuera de alcance
y agrega a las notas de la tarea la línea `Pre-mortem: yes (lessons: …)`. Está **apagado por defecto** y es solo texto:
`create_task` no lo exige ni lo comprueba.

`register_project` acepta `premortem="on"` u `"off"`; si no se indica, la respuesta pide al agente que le pregunte a
usted. Si acepta en ese momento, pegue también las instrucciones nuevas para Claude: las entregadas al registrar no lo
incluyen. Para activarlo en un proyecto existente, pida `update_project("<nombre>", premortem="on")` y después
`project_instructions("<nombre>")`: vuelva a pegar las instrucciones del proyecto en Claude y agregue la sección del
pre-mortem, que va aparte del bloque, en los archivos CLAUDE.md/AGENTS.md que quiera. ratifact no edita esos archivos.
Al apagarlo, el texto que ya pegó no se quita solo.
`ratifact doctor` muestra la opción cuando está definida.

### Modelos por rol (`settings.json`)

El valor global de los modelos por rol vive en `settings.json`, en la misma carpeta que el `projects.json` activo
(p. ej. `~/.config/ratifact/settings.json`). Lo crea el usuario a mano (`ratifact install` no lo escribe):

```json
{"models": {"explore": "haiku", "write": "sonnet", "verify": "sonnet"}}
```

Se lee en cada llamada. Las excepciones de un proyecto (`update_project(..., models=...)`) ganan rol por rol; los
roles que el proyecto no define se heredan del global. Si hay al menos un rol configurado,
`update_task(..., "in_progress")` agrega un bloque "Model routing" con cada rol, su modelo y su origen
(global/project): es la petición explícita del usuario de fijar ese modelo al delegar el rol a un sub-agente; un
cliente que no permite elegir el modelo de sub-agentes lo ignora, y los roles sin modelo usan el de la sesión. Sin
configuración la respuesta no cambia. Un `settings.json` inválido no rompe ninguna herramienta (se ignora con un
aviso en ese bloque) y `ratifact doctor` lo reporta sin modificarlo; doctor muestra además los modelos efectivos de
cada proyecto (o `models: session default`).

La configuración de modelos por cliente no existe aún: los modelos de `settings.json` son un único valor para todos los
clientes. ratifact mantiene una sola tabla en código con los clientes que aplican modelos por rol (hoy solo Claude
Code). En un cliente de esa tabla, `routing` graba los modelos efectivos por rol (`explore=…,write=…,verify=…`); en
cualquier otro cliente (Codex, Antigravity, Pi, Claude Desktop o `unknown`), los roles corren en el modelo de la sesión,
`routing` graba `models=client-default` en lugar de afirmar modelos no aplicados y la línea Workers registra lo que
realmente corrió. Como en esos clientes todos los roles comparten el modelo de la sesión, la verificación de respaldo
en otro modelo no está disponible y se declara en Workers con `skipped: backup-verify — note: <motivo>` (nota
obligatoria; en un cliente de la tabla, usar `skipped: backup-verify` genera un aviso porque ese cliente sí puede
verificar en otro modelo). Las tareas ya registradas nunca se reescriben.

No cubre renombrar un proyecto ni mover la ubicación de su memoria (`.ratifact/<nombre>` o la clave `"memoria"`):
para eso edite `projects.json` a mano y mueva la carpeta con `git mv`/`mv` según corresponda.

### Consumo de tokens en `report`

`ratifact report` puede mostrar el consumo real de tokens de cada tarea ejecutada con Claude Code, separado entre la
sesión principal y los trabajadores y por modelo (para evaluar si delegar ahorra presupuesto del modelo principal).
Está desactivado por defecto: se activa con `"token_usage": "on"` en `settings.json`, junto a `"models"` y
`"delegation"` (`"off"` o ausente lo deja apagado; un valor inválido se trata como apagado y `ratifact doctor` lo
reporta). Con la función apagada, `report` no abre ningún archivo de transcripciones.

```json
{"token_usage": "on"}
```

- Fuente: las transcripciones locales de Claude Code, `$CLAUDE_CONFIG_DIR/projects` o, si no, `~/.claude/projects`.
  Solo lee campos de metadatos de cada línea (fecha, carpeta de trabajo, rama, modelo, ids y los cuatro contadores de
  tokens de `usage`), nunca el contenido de ningún mensaje. No se guarda nada: se calcula en cada ejecución.
- El consumo de una tarea cuenta las sesiones del proyecto (cualquier línea cuya carpeta de trabajo sea la del
  proyecto o esté dentro, también en proyectos multi-repo) que estaban activas en el momento en que la tarea pasó a
  `in_progress` o a `in_review` (una línea a menos de dos minutos de ese momento). De esas sesiones cuentan los
  mensajes entre su `in_progress` y su siguiente `in_review` (una ventana por ejecución), en cualquier rama. Si
  varias sesiones estaban activas en el mismo momento, solo cuentan las que tienen una línea en la rama de la tarea
  dentro de la ventana; si ninguna la tiene, la tarea se muestra como `ambiguous`. Cada mensaje se cuenta una vez y
  nunca para dos tareas.
- Por tarea con `routing:` del período: su política de delegación y, para la sesión principal y para los
  trabajadores (con su número), `in`, `out`, `cache write` y `cache read` por modelo. Por proyecto, el promedio por
  tarea de tokens de salida y de lectura de caché de las tareas delegadas y no delegadas, sobre las tareas con datos, con la mediana por tarea en una segunda línea.
  Una tarea cuyas ventanas suman más de 8 horas lleva el aviso `long window` (puede incluir otro trabajo de la misma
  sesión); se muestra y cuenta. Solo entran en
  los promedios las tareas con una línea `Workers` válida en su resultado; una tarea sin ella (por ejemplo, en curso)
  se muestra con sus cifras pero no cuenta en ningún grupo.
  Una tarea sin datos (transcripciones ya borradas) muestra `no data`; una tarea `ambiguous` queda fuera de los resúmenes.
  Las tareas con `models=client-default` (y las anteriores cuyo `client=` queda fuera de la tabla de modelos por rol) se
  agrupan aparte como `models not applied` y se excluyen del consumo de tokens por modelo.
- Solo cubre Claude Code; Claude Code borra las transcripciones pasado su período de retención, así que las tareas
  viejas pierden sus datos. El desglose es por modelo, no por rol.

### Política de delegación

Si una tarea se delega lo decide ratifact al planificar, no el agente que la ejecuta. `"delegation": "required" |
"suggested" | "off"` va en `settings.json` junto a `"models"` (global; por defecto `required`). Excepción por proyecto:
`update_project(name, delegation="off")` (`inherit` la quita; un valor desconocido se rechaza con la lista de válidos).
Excepción por tarea, fijada en la planificación: `create_task(..., delegation="off")` o
`amend_task(..., delegation="required")` (solo en todo o changes_requested), guardada como `delegation:` en el
frontmatter. Precedencia: tarea > proyecto > global > `required`. Criterio para `off`: la tarea toca seguridad, es
transversal o depende de diagnosticar una causa que la especificación aún no conoce.

- `required`: `update_task(..., "in_progress")` devuelve un bloque "Delegation" imperativo: la sesión principal
  orquesta y no escribe el código; exploración en un trabajador explore, implementación en trabajadores write,
  verificación en un trabajador verify que no vio la implementación, cada uno con el modelo de su rol (o el de la
  sesión); los encargos llevan la especificación completa, empiezan por la intención de la tarea, enuncian la regla de cada decisión aplicable, no añaden valores por defecto que la especificación deja abiertos y piden al trabajador que pare y reporte ante contradicciones; el orquestador revisa el diff completo antes de
  in_review; si un escritor falla la verificación dos veces, el orquestador toma la implementación y lo declara como
  `escalated: write`.
- `suggested`: el bloque es una sugerencia. `off`: no hay bloque de delegación.
- El resultado lleva una línea propia, separada de `Integrations used:` (que solo nombra integraciones, nunca roles):
  `Workers: explore/haiku×1, write/sonnet×2, verify/sonnet×1` (más `escalated: write` si corresponde) o
  `Workers: none — reason: <motivo>`. Con `required`, `update_task(..., "in_review")` sin una línea Workers válida
  cambia el estado igual pero responde con un aviso.
- Formato ampliado: `Workers: <rol>/<modelo>×<n>, …[, rework: <rol>×<n>, …][, escalated: <rol>][, skipped: explore][, skipped: backup-verify][ — note: <texto libre>]`.
  `<rol>/<modelo>×<n>` cuenta solo los encargos iniciales, incluso con varios trabajadores del mismo rol en paralelo (dos
  escritores en paralelo son `Workers: write/sonnet×2`); `rework: <rol>×<n>` cuenta los reenvíos de ese rol causados por
  un defecto que encontró el verificador o la revisión del diff del orquestador (el rol debe figurar entre los
  trabajadores, n ≥ 1). La nota empieza en ` — note:` (canónico) o en ` - note:` / ` -- note:`, y se aceptan
  `none - reason:` / `none -- reason:` (`Workers: write/sonnet×1 - note: x`); un guion ASCII en cualquier otro lugar
  (`Workers: write/sonnet×1 - resumed once`) no separa nada y es un token inválido. El parser ignora el texto de la nota. Sin paréntesis: el retrabajo va en
  `rework:`, los comentarios en `— note:`. Ejemplo:
  `Workers: explore/haiku×1, write/sonnet×1, verify/sonnet×1, rework: write×1 — note: diff review found a missing test`.
  La exploración solo puede omitirse si la sesión principal ya exploró los archivos de la tarea en esa misma sesión: se
  declara con `skipped: explore` en la cabeza de la línea y el motivo va en la nota, que entonces es obligatoria
  (`Workers: write/sonnet×1, verify/sonnet×1, skipped: explore — note: already explored while planning`; sin nota, o
  junto a un trabajador explore, la línea es inválida; write y verify nunca pueden omitirse). Si el modelo de verify no
  está disponible (límite de uso o error de la API), la verificación se relanza en un trabajador verify nuevo con otro
  modelo disponible que no sea el del escritor, indicado en `Workers:` con su rol/modelo y el motivo en la nota; nunca se
  omite. En clientes fuera de la tabla de modelos por rol (`models=client-default`), la verificación corre igual en el
  modelo de la sesión y la verificación de respaldo no disponible se declara con `skipped: backup-verify — note: <motivo>`
  (nota obligatoria; en un cliente de la tabla, `skipped: backup-verify` genera un aviso blando en `in_review`). Con
  `required`, una línea válida sin trabajador explore ni `skipped: explore` recibe un aviso blando en `in_review`.
  Las líneas del formato anterior (sin `rework:` ni nota) siguen siendo válidas.
- Corrección sin duplicar: si el aviso dice que la línea es inválida, propone una corregida cuando puede derivarla;
  enviar solo esa línea con `update_task(..., "in_review")` reemplaza la línea `Workers:` del último bloque de
  resultado (o la agrega ahí) en lugar de crear un bloque nuevo.
- Auditoría: al pasar a in_progress se graba en el frontmatter `routing: explore=<m>,write=<m>,verify=<m> ·
  delegation=<política> · build=<build> · at=<hora ISO 8601, a minutos>` en clientes que aplican modelos por rol
  (`session` si el rol no tiene modelo; se sobrescribe en cada reejecución; `build=` y `at=` solo en las tareas nuevas:
  las tareas anteriores conservan la forma corta y se siguen leyendo), o `routing: models=client-default ·
  delegation=<política> · build=<build> · at=<hora>` en cualquier otro cliente (incluido `unknown`). `ratifact report`
  agrupa aparte como `models not applied` las tareas con `models=client-default` y las anteriores cuyo `client=` no está
  en la tabla, excluyéndolas de las comparaciones por build y por modelo sin reescribir tareas existentes. `ratifact
  report` toma el período de `at=` cuando existe (si no, de `updated`). `ratifact report`
  mide el cumplimiento por proyecto (tareas required con trabajadores reales, escalamientos) y compara tareas
  delegadas y no delegadas en revisiones y en duración in_progress → in_review; las tareas sin `routing:` se cuentan
  aparte. El routing también termina con `· client=<nombre>/<versión>`, tomado del `clientInfo` MCP de la
  inicialización (saneado: sin espacios, sin `·`, sin saltos de línea, máximo 64 caracteres; `client=unknown` si no
  hay dato) y cada registro nuevo de `uso.jsonl` lleva el campo `client`; se graba el valor recibido, sin normalizar.
  `ratifact report` mide además, entre las tareas delegadas (última línea `Workers:` válida de cada una),
  cuántas tuvieron rework, los reenvíos totales por rol, los escalamientos y la tasa de retrabajo (con rework /
  delegadas), y desglosa por cliente (`client=` del routing, `unknown` si falta) tareas, cumplimiento de la delegación
  y tasa de retrabajo. `ratifact doctor` muestra la política efectiva de cada proyecto (p. ej. `delegation=required (global)`).

### Desfase de versiones
Hay tres copias de ratifact: la fuente (este repositorio), la instalación (directorio de uv tool, al que enlazan las
skills /run-task) y el servidor en ejecución (un `ratifact serve` por cliente, que conserva el código con el que
arrancó). Se desfasan al integrar sin reinstalar o al reinstalar sin reiniciar un cliente. Procedimiento tras cada
cambio: integrar en main → `uv tool install --reinstall ~/Projects/.memoria-proyectos` → reiniciar todos los clientes
(Claude Desktop, Claude Code, Codex, Pi) → `ratifact doctor`.

- **Build:** cada servidor calcula al arrancar `<versión>+<7 hex>` (hash del contenido de su paquete, skills incluidas,
  sin bytecode). `get_context` lo muestra en su primera línea (`ratifact <build>`) y `routing:` lo graba por tarea.
- **Servidor obsoleto:** el servidor vuelve a mirar sus propios archivos (solo stat, caché de 5 s). Si cambiaron o
  faltan desde que arrancó, `get_context` muestra debajo del build un aviso ⚠ para reiniciar ese cliente, las demás
  herramientas anteponen el mismo aviso y `update_task(..., "in_progress")` se rechaza sin modificar nada: reiniciar
  el cliente y repetir el paso.
- **Fuente más nueva que la instalación:** si uv instaló ratifact desde una carpeta local (su recibo de instalación),
  `doctor` y `get_context` comparan el paquete de esa carpeta con el instalado y piden reinstalar, con el comando. Las
  instalaciones desde PyPI no muestran este aviso.
- **`ratifact doctor`** lista además los procesos `ratifact serve` vivos (PID, hora de inicio y proceso padre). Como la
  reinstalación reescribe todos los archivos aunque no cambien, un proceso anterior a la instalación se marca solo si
  su contenido difiere: cada servidor deja su build de arranque en `~/.local/state/ratifact/servers/<pid>.json`
  (se borra al salir y los PID muertos se limpian al arrancar). Mismo contenido → "nada que hacer"; sin
  registro (servidor anterior a esto) → "el contenido puede ser idéntico" y `get_context` en ese cliente da la
  respuesta definitiva. doctor solo lee: no escribe, no envía señales ni termina procesos (Linux y macOS; en otros
  sistemas informa que el listado no está disponible).
  Solo cuenta como servidor el proceso con ese registro: el envoltorio con el que Claude Desktop en Linux lanza el
  MCP (su padre, que también muestra `ratifact serve` en la línea de comando, sin registro) se muestra dentro de la
  entrada de su servidor ("wrapper <pid>, <cliente>"), y cualquier otro proceso sin registro se lista aparte como
  "Unregistered processes" y no cuenta. En Windows nativo la CLI se detiene con el mensaje de plataforma antes de ejecutar
  cualquier subcomando, así que doctor no llega a correr allí; dentro de WSL doctor lo indica y advierte de un
  repositorio registrado bajo `/mnt/` (lento y con diferencias de git).
- El autodiagnóstico del servidor funciona igual: una huella distinta se confirma una vez con el hash de contenido,
  así que reinstalar con el mismo código no dispara el aviso ni el rechazo de `in_progress`.

`ratifact install --apply` y `ratifact upgrade --apply` terminan recordando reiniciar los clientes y verificar con
`ratifact doctor`. Un servidor anterior al registro de build/PID no se autodiagnostica; `doctor` sí lo muestra.

## 5. Tareas de código (Claude Desktop → Claude Code)
Flujo: en Claude Desktop se acuerda un cambio y se registra con `create_task` → queda `.project/tasks/T-NNN.md` →
en Claude Code, dentro del repositorio, se ejecuta `/run-task T-NNN` (que empieza leyendo la tarea con `read_document`) → Claude Code crea la rama, implementa, corre las pruebas
del proyecto ("How to verify") y deja la tarea `in_review` (o `failed`) con el resultado → usted revisa la rama e integra.

`create_task` avisa cuando un archivo de código listado en `files` ya tiene más de 500 líneas en la rama principal
(`main_branch` si está configurado, o `main`/`master`; la tarea se crea igual), para decidir con el usuario entre un
criterio de no crecimiento o un refactor previo. Al verificar, `/run-task` reporta hallazgos estructurales objetivos
del diff (archivos grandes que crecieron, funciones de más de 80 líneas, bloques duplicados) sin fallar la tarea por
ellos, y el resultado los declara en una línea `Structure:`; `update_task(..., "in_review")` avisa si falta esa línea.

Si el proyecto (o el repositorio de la tarea) tiene `size_baseline`, `update_task(..., "in_review")` lee el archivo con
git en la rama principal (`main_branch` o `main`/`master`) y en el commit de la tarea (`commit`; si se omite, la rama
de la tarea) sin tocar el árbol de trabajo, y agrega al bloque de resultado guardado una línea `Baseline:` con una de
estas formas: `Baseline: unchanged`, `Baseline: lowered only (<k>)`, `Baseline: new file (<n> rows)`,
`Baseline: missing`, `Baseline: <n> row(s) added (<ruta> <valor>; …); <m> value(s) raised (<ruta> <antes>→<después>; …); <k> lowered/removed`
(omitiendo las partes en cero) o `Baseline: changed, unparseable (+<a>/-<b> lines)` si alguna fila no tiene formato
`ruta<TAB>entero` (se ignoran líneas vacías y las que empiezan con `#`). El estado cambia siempre; si git falla o la
carpeta no es un repositorio, no se agrega la línea y la respuesta avisa.

Además, `update_task(..., "in_review")` comprueba con lecturas de git (sin `fetch` ni cambios de referencias) si el
commit de la tarea (o la punta de su rama) contiene la rama principal local y `origin/<principal>` cuando existe, y si
la principal local está atrasada, dejando una línea `Branch base:` en el bloque de resultado guardado. La respuesta solo
avisa cuando faltan commits, la principal local está atrasada o git falla (en ese caso no se agrega la línea y el estado
cambia igual).

Instalación del comando: una sola vez por equipo, con los enlaces globales de la sección 12 (no se copia por repositorio).
Claude Code debe tener el MCP registrado (sección 2) para leer y actualizar la tarea.

Las instrucciones del proyecto en claude.ai (`project_instructions`) ya incluyen el flujo: `create_task` con goal,
criterios verificables, ADR aplicables, archivos y fuera de alcance; el comando `/run-task T-NNN`; `amend_task` para
ampliar una tarea que todavía no corrió; `list_documents` sobre `.project/tasks` y `read_document` con el id de la tarea para revisar; `request_changes` con findings y
criterios adicionales para pedir correcciones; `merged`/`discarded` solo con confirmación del usuario.

`amend_task(project, id, additional_criteria="", notes="")`: solo para tareas `todo` o `changes_requested`
(otro estado → error que lo nombra). Agrega un bloque fechado "### Amendment N" (sub-etiquetas **Additional criteria** y
**Notes**) en la sección "## Amendments" de la spec, antes de "How to verify"; los criterios originales no se tocan. Un
commit por enmienda; al menos uno de los dos campos; una enmienda idéntica dentro de la ventana de idempotencia
no se escribe de nuevo.

`read_document(project, "T-NNN")` (o con la ruta de la tarea), sin rango: brief de trabajo de una tarea en lugar del
archivo completo, precedido por una línea que explica cómo obtener el archivo con un rango explícito: frontmatter, spec
completa (con las enmiendas), estado vigente de cada decisión aplicable al momento de leer (sin modificar la tarea),
el bloque relevante según el estado (`changes_requested` → la última Review;
`in_review`/`failed` → el último resultado; `in_progress` → la última Review si es el último bloque) y un índice de una
línea (título · rango de líneas · tamaño) de los demás bloques Result/Review, legibles con `read_document` y ese rango.

Ciclo de revisión: `todo` → `in_progress` → `in_review` → (`changes_requested` → `in_progress` → `in_review`)* →
`merged`. Una tarea devuelta se corrige en la misma rama con commits nuevos; cada devolución queda como "Review N" en la
tarea (con **Findings** y **Additional criteria**). `update_task` rechaza pasar de `in_review` a `todo`: devolver es
siempre `request_changes`. El parámetro `status` solo acepta los valores en inglés; cualquier otro devuelve un error con
la lista de los válidos.

Pendientes que resuelve una tarea: `create_task(..., resolves="P-001 (partial)")` — ids separados por
coma, cada uno opcionalmente con `(partial)` (sin distinguir mayúsculas ni espacios; `p-1` vale como `P-001`; el marcador `(parcial)` se retiró y se rechaza). Cada id
debe existir y estar abierto; si alguno no, la herramienta lo rechaza nombrando los inválidos y no escribe nada. Se guarda
en el frontmatter (`resolves: P-001 (partial)`) y como sección "## Resolves" de la tarea; sin `resolves`, ni
campo ni sección. Al marcar la tarea `merged`, la respuesta recuerda cada pendiente declarado que siga abierto: los completos
con la llamada a `close_pending` y los parciales con cómo registrar lo que falta: una nota anexada al archivo del
pendiente con `update_document(..., mode="append")`, o cerrarlo con `close_pending` y abrir el resto con `add_pending`. Nunca se cierra ni se modifica un
pendiente automáticamente.

## 6. Ubicación de la memoria
Con la clave `"memoria"` en `projects.json`, la memoria vive fuera del repositorio del código (repo git propio) y no depende
de la rama activa. Recomendado para todos los proyectos. Las herramientas siguen usando rutas `.project/...`.
Sin esa clave, la memoria es `<carpeta de proyectos>/.ratifact/<nombre>`; una que todavía vive en la
ruta por defecto vieja `.memorias/<nombre>` se sigue encontrando ahí hasta que `ratifact upgrade --apply` la mueve.
Las claves de cada proyecto en `projects.json` se leen en español (`ruta`, `memoria`, `escritura`, `pruebas`,
`integraciones`) o en inglés (`path`, `memory`, `writable`, `tests`, `integrations`); si están las dos, gana la inglesa.
Al escribir se conserva la grafía que ya tiene la entrada. Renombrar las claves y mover las memorias de `.memorias/` a
`.ratifact/` es `ratifact upgrade --apply` (sección 0), nunca la migración automática.

## 7. Telemetría
Cada llamada a una herramienta agrega una línea a `~/.local/state/ratifact/uso.jsonl` (`$XDG_STATE_HOME/ratifact/`; hasta
antes de instalarse como paquete era `<repo>/logs/uso.jsonl`, y `ratifact upgrade` lo copia si el nuevo no existe) con herramienta, proyecto,
tamaños, duración y error; nunca el contenido. Resumen: `ratifact report --days 7` (opcional `--project game`).
El informe lee el mismo log que escribe el servidor: `--log <ruta>` si se indica, si no `RATIFACT_LOG`, y si no `~/.local/state/ratifact/uso.jsonl`. Las filas guardan el nombre inglés de la herramienta; las anteriores
a la v1 (nombre en español) se traducen al agregar, así el historial suma por herramienta. Si el archivo no existe, lo informa con su ruta y termina con error.
`get_context` avisa cuando INDEX.md acumula 5 o más cambios sin regenerarse.
Arranque compacto: `get_context` ya no incluye `OPEN.md`. Después de INDEX.md muestra
"# Open items (N)" con una línea por pendiente abierto (`- P-NNN · <tema> (<fecha>)`, en orden numérico, tema
cortado a 100 caracteres, sin extracto ni dueño) y cierra con `Detail: read_document("<proyecto>", "P-NNN")`; sin
pendientes abiertos, solo "# Open items (0)". "Recently closed" no sale en el arranque. `OPEN.md`
sigue generándose en disco. Al final, la línea "Content language: <content_language> — …" pide escribir el contenido de
los registros en ese idioma; las respuestas de las herramientas son siempre en inglés.
El resumen de `ratifact report` agrega el tamaño de `get_context` por proyecto (p50/máx en caracteres y ~tokens,
con aviso si el p50 supera la referencia de 2.000 tokens = 8.000 caracteres) y la sección "Pendientes abiertos
referenciados por tareas integradas": por proyecto, los declarados en `resolves` y los mencionados en el texto de la
tarea (spec —objetivo, criterios, revisiones— y Result; no cuentan Out of scope, Notes, How to verify ni Resolves),
con la tarea y su fecha de integración. Lee memorias v1 y v2. Además, `ratifact report` incluye una sección de solo lectura con el flujo
de tareas por proyecto, calculado desde el historial git de cada memoria: mediana y promedio de permanencia por estado
(`todo`, `in_progress`, `in_review`, `changes_requested`), proporción de retrabajo y trabajo en curso actual. La marca
informativa (`longest wait`) se asigna al estado de cola con mayor mediana, comparando solo `todo`, `in_review` y
`changes_requested`; `in_progress` es ejecución, no espera, y nunca la lleva. Recuerda que la cola más larga suele formarse delante
de la restricción.

## 8. Confirmación de decisiones
Toda decisión nace como propuesta. La única vía a "acordada" es `accept_decision`, que exige la frase literal del
usuario (`user_quote`, guardada en el ADR) y debe requerir aprobación en cada cliente. `id` puede ser un id o una lista
de ids (máximo 30, una sola `user_quote`, todo o nada, un solo commit). Si la propuesta se creó con
`propose_decision(..., supersedes="ADR-NNN")` (id de una decisión aceptada), al aceptarla la anterior pasa a
`superseded` en el mismo commit y ambas quedan vinculadas (`supersedes` / `superseded_by`):
- Claude Desktop: Configuración → conectores/MCP → ratifact → `accept_decision` → requiere aprobación.
- Claude Code: `"mcp__ratifact__accept_decision"` en `permissions.ask` de `.claude/settings.json` (`ratifact install` renombra los `mcp__memoria-proyectos__…` existentes).
- Pi: sin permisos configurables; la evidencia queda en la sección "Confirmación" del ADR.

## 9. Revisar propuestas
Desde el chat: "revisa las propuestas pendientes" → `review_proposals` muestra todas con su detalle. Por cada una:
confirmar (`accept_decision`, con aprobación), ajustar (nueva decisión + `supersede_decision`) o descartar
(`reject_decision`, con motivo; queda en el historial como descartada).
Con formularios: "decidamos las propuestas" → `decide_proposals` abre un formulario por propuesta en la aplicación
(accept / reject / adjust / postpone + comment). La respuesta viene directo del usuario, sin pasar por el
modelo. Si la aplicación no soporta formularios (MCP elicitation), la herramienta lo indica y se usa el flujo por chat.

## 10. Aprobaciones en Claude Desktop
Crear registros en la memoria debe pasar por usted; modificar o leer, no. Marque como "requiere aprobación":
`propose_decision`, `add_pending`, `create_task`, `create_document`, `register_project` y `accept_decision`. Las aprobaciones se guardan por nombre de servidor y de herramienta: tras pasar a la clave
`ratifact` hay que marcarlas de nuevo; `ratifact install` lo recuerda en sus pasos manuales.
Deje en "permitir siempre" el resto (lecturas, `amend_task`, `update_document` sobre archivos existentes, `update_task`,
`update_index`, `log_session`, `reject_decision`, `supersede_decision`). El servidor no tiene herramientas
para borrar archivos: nada se elimina, solo cambia de estado. En Claude Code no se usan aprobaciones para el código.

## 11. Pruebas
Desde esta carpeta: `uv run --with pytest --with "mcp>=1.2,<2" pytest -q` (o `python3 -m pytest -q` con pytest y mcp instalados).
Corren contra una carpeta temporal: no tocan `projects.json`, la telemetría ni los proyectos reales.
`test_cobertura.py` falla si se agrega una herramienta sin pruebas (el criterio 1 de estabilización: suite pytest en verde que cubra todas las herramientas).

## 12. /run-task global (una vez por equipo)
`/run-task` es genérico: la fuente es `ratifact/skills/run-task/SKILL.md`, que viaja dentro del paquete instalado
(`skills/` y `run-task.md` en la raíz del repositorio son enlaces a ella). `ratifact install --apply` lo enlaza desde la
copia instalada (nunca desde la copia de trabajo), así existe en todos los proyectos:

- Claude Code: `~/.claude/skills/run-task` (el enlace antiguo `~/.claude/commands/run-task.md` se borra si es nuestro)
- Pi: `~/.pi/agent/prompts/run-task.md` (y `~/.pi/agent/skills/run-task` si existe esa carpeta)
- Codex: `~/.codex/skills/run-task` y `~/.agents/skills/run-task` (según la versión lee una u otra; se enlaza la carpeta
  entera porque Codex no sigue un `SKILL.md` enlazado como archivo)

Un destino que ya existe como archivo o carpeta real (no enlace) nunca se reemplaza: el plan pide borrarlo a mano.
Si usa gentle-shell independiente, enlace también `~/.gentle-shell/agent/prompts/run-task.md` a la misma fuente.

Las copias de verificación se crean con `git archive` (solo archivos versionados), nunca copiando el árbol ni datos de producción; antes de cerrar se borran solo las copias y datos temporales creados en esta sesión, y el resultado conserva evidencia autocontenida sin citar archivos temporales.

## 13. Versión de esquema de la memoria

Cada memoria declara en `schema.json` el formato con que fue escrita y el idioma de su contenido:
`{"version": 2, "content_language": "es"}`. Hoy es v2: carpetas `decisions/`, `pending/`, `sessions/`, `tasks/`;
vistas `DECISIONS.md` y `OPEN.md`; claves, estados y títulos de sección en inglés (`docs/v1-english-naming.md` §5–§6).
Las memorias nuevas nacen en v2 con `content_language` `"en"`; las migradas, con `"es"`.

Migración automática (v1 → v2), en el **primer acceso** a cada memoria (cualquier herramienta con
`project`, también las de solo lectura), bajo el bloqueo:

- Precondiciones: la memoria es un repo git con al menos un commit y `git status` limpio (salvo `.lock`). Si no, la
  herramienta responde un error que explica por qué y no se toca nada.
- Antes de cambiar nada crea el tag `pre-v2` (si existe, `pre-v2-2`, `-3`, …).
- Un solo commit `memory: migrate schema v1 → v2`: renombra las carpetas con `git mv` (historia preservada), cambia
  las claves y los estados del frontmatter, los títulos de sección conocidos y, dentro de los bloques "Revisión N",
  las etiquetas `**Observaciones**`/`**Criterios adicionales**`; regenera `DECISIONS.md`/`OPEN.md` y borra
  `acuerdos.md`/`abiertas.md`. El resto del cuerpo, las citas del usuario, `INDEX.md` y `docs/` no cambian. El cuerpo del
  commit lista lo que quedó como estaba: claves desconocidas y títulos de texto libre.
- Si algo falla (un paso o el commit), la memoria vuelve exactamente al tag (y se borra el tag); la herramienta da el
  error y la próxima llamada lo reintenta.
- Vuelta atrás manual: `git -C <memoria> checkout pre-v2` (o `reset --hard pre-v2`) devuelve el árbol anterior.
- Solo se escribe `schema.json`: al migrar una memoria v0/v1, `esquema.json` se elimina en el mismo commit (en memorias
  v2 ya migradas anteriormente, un `esquema.json` existente no se toca).
- Despliegue: reinicie todos los clientes (Claude Desktop, Claude Code, Pi, Codex) antes de la primera llamada.
- Las vistas generadas (`DECISIONS.md`, `OPEN.md` y sus nombres anteriores `acuerdos.md`, `abiertas.md`) nunca se
  escriben a mano. Los alias de rutas v1 fueron retirados: use siempre las rutas v2 (`.project/tasks/…`,
  `.project/DECISIONS.md`, etc.).

Una memoria más nueva que el servidor (p. ej. otro equipo con una versión posterior) no se modifica: el servidor pide
actualizar ratifact. `list_projects` muestra la versión de cada memoria.

Para desarrolladores: un cambio de formato sube `VERSION_ESQUEMA` y agrega la función de migración en `MIGRACIONES`
(con los mismos resguardos: repo limpio, tag `pre-vN`, un commit y vuelta atrás), con su prueba en
`tests/test_esquema.py`; la de v2 está en `ratifact/migracion_v2.py` y `tests/test_migracion_v2.py`.

## 14. Codex (CLI, extensión de IDE y app de escritorio)

Las tres comparten `~/.codex/config.toml`. La ejecución completa de `/run-task` está validada con Codex CLI; no se
validó en la extensión de IDE ni en la app de escritorio. Lo configura `ratifact install --apply` (sección 1) con una
edición acotada:
solo reescribe las tablas `[mcp_servers.memoria-proyectos]`/`[mcp_servers.ratifact]` y sus subtablas (conserva las
variables de entorno del usuario en `[mcp_servers.ratifact.env]`, tanto si venían en `.env` como en `env = { ... }` en
línea, quitando solo `MEMORIA_PROYECTOS_*` —y una `RATIFACT_CONFIG` inexistente si existe la configuración por
defecto— y omitiendo `.env` si no queda ninguna; renombra las `.tools.<herramienta>` con su `approval_mode`) y deja el
resto del archivo byte por byte. Queda:

```toml
[mcp_servers.ratifact]
command = "<home>/.local/bin/ratifact"
args = ["serve"]
```

Si el servidor está definido de otra forma (tabla en línea, claves con puntos), no toca el archivo y da las
instrucciones para hacerlo a mano.

Codex eliminó los comandos personalizados (`~/.codex/prompts`) en marzo de 2026; `/run-task` se instala como skill
(enlaces de carpeta de la sección 12; Codex no sigue un `SKILL.md` enlazado como archivo) y se invoca con `$run-task T-NNN`. Codex lee `AGENTS.md`
de forma nativa, pero solo desde la raíz del repo git hacia abajo: en proyectos de varios repos ponga el bloque en la
carpeta raíz (si abre Codex ahí) y en el `AGENTS.md` de cada repo. Si hay otra memoria de agente instalada (engram),
el servidor declara en sus instrucciones MCP que ratifact es la fuente de verdad del proyecto.

### Limitaciones conocidas en Codex

**Sandbox.** Codex ejecuta los comandos en un sandbox que restringe la red y la escritura fuera del proyecto. Un
comando de verificación que descarga dependencias (por ejemplo `uv run --with ...`) puede no arrancar. El síntoma
típico es un error de resolución de nombres (DNS) hacia el índice de paquetes, o una caché de paquetes en solo
lectura.

El perfil de permisos con el que corre Codex necesita acceso de red y escritura en la caché del gestor de paquetes.
Ejemplo para `~/.codex/config.toml` (comprobado con Codex CLI 0.169; los nombres de las claves pueden cambiar entre
versiones), donde la entrada de `filesystem` es la ruta absoluta de la caché de su gestor de paquetes (escríbala
absoluta, sin `~`), aquí la de uv:

```toml
[permissions.<profile>.network]
enabled = true

[permissions.<profile>.filesystem]
"/home/<user>/.cache/uv" = "write"
```

`codex sandbox <comando>` ejecuta un comando dentro del sandbox, y con `-c` se prueba un cambio de permisos antes de
aplicarlo. Activar la red la abre por completo en esa configuración: una lista de dominios permitidos no la limitó en
la comprobación. No se recomienda desactivar el sandbox como configuración general.

Un proyecto cuyas pruebas usan Docker o Testcontainers necesita además acceso al socket de Docker. Permitirlo equivale
a control total sobre el daemon de Docker. Esa combinación con el sandbox activo no ha sido comprobada por el
proyecto.

**Modelos por rol.** La configuración de modelos por cliente no existe aún: los modelos de `settings.json` son un único
valor para todos los clientes y Codex corre los roles en el modelo de la sesión. `update_task(..., "in_progress")` graba
`models=client-default` en `routing:` y la verificación de respaldo en otro modelo se declara no disponible en `Workers:`
con `skipped: backup-verify — note: <motivo>` (vea "Modelos por rol" en la sección 4).

## 15. Idempotencia de creación

`propose_decision`, `add_pending` y `create_task` son idempotentes: si ya existe un registro del
mismo tipo (un ADR no compite con una tarea ni con un pendiente, aunque el texto del título coincida) con el
mismo título normalizado (sin distinguir mayúsculas, recortando los extremos y colapsando espacios internos),
**creado en los últimos `VENTANA_IDEMPOTENCIA_MINUTOS` minutos** (10 por defecto) en el mismo proyecto, Y QUE
TODAVÍA ESTÁ EN SU ESTADO INICIAL ("proposed" para ADR, "open" para pendientes, "todo" para tareas),
la llamada no crea ningún archivo nuevo, no hace commit, y devuelve el id del registro existente avisando que
ya estaba registrado (en el caso de una tarea, con el comando `/run-task T-NNN` para repetírselo al usuario).
`amend_task` aplica la misma ventana a una enmienda idéntica de la misma tarea.

La condición de estado inicial es deliberada: un registro que ya cambió de estado (rejected, superseded,
closed, in_progress, in_review, changes_requested, merged, failed, etc.) significa que un humano ya intervino sobre
él, así que nunca cuenta como duplicado aunque sea reciente. Esto cubre el flujo normal de "proponer → el
usuario pide un cambio → descartar/cerrar y volver a registrar corregido", que no debe confundirse con un
reintento perdido (un reintento genuino de un cliente que perdió la respuesta siempre encuentra el registro
todavía en su estado inicial, porque nadie tuvo tiempo de tocarlo).

Esto existe porque la llamada a una tool puede perderse en la capa del cliente (p. ej. Claude Desktop con un
timeout de 120 s) sin que el modelo sepa si el servidor llegó a ejecutarla; con esto, reintentar a ciegas es
seguro. No hay idempotency key del cliente (fuera de alcance v1): la detección es solo por título + estado +
antigüedad. La telemetría registra estas llamadas como exitosas (`error: false`) con un flag `duplicado: true`,
y `ratifact report` reporta cuántas creaciones fueron duplicados detectados.


## 16. Code layout

El punto de entrada es el comando `ratifact` (`ratifact.cli`, también invocable con `python -m ratifact`; sección 0). El código
vive en `ratifact/`; ningún módulo supera 300 líneas y no hay importaciones circulares:

| Módulo | Responsabilidad |
|---|---|
| `ratifact/cli.py` | Comando `ratifact` (`serve`, `install`, `report`, `doctor`, `upgrade`, `--version`); `servidor()` carga herramientas y prompts. |
| `ratifact/instalar.py`, `ratifact/instalar_extras.py` | `ratifact install`: plan y ejecución; permisos de Claude Code, bloque de CLAUDE.md/AGENTS.md y enlaces de `/run-task`. |
| `ratifact/clientes.py`, `ratifact/clientes_toml.py`, `ratifact/clientes_env.py` | Clientes MCP (Claude Desktop, Claude Code, Pi, Codex): detección, estado (también para doctor), conservación y saneo de variables de entorno y edición de su configuración; la de Codex es una edición acotada del TOML. |
| `ratifact/archivos.py` | Escritura segura de archivos de otros programas: validación, respaldo `.bak-ratifact-<fecha>` y reemplazo atómico. |
| `ratifact/skills/` | Skill `run-task`, incluida en el paquete. |
| `ratifact/rutas.py` | Rutas sin projects.json: configuración nueva/vieja, log por defecto (XDG), copia de trabajo o instalación fija y repositorio de origen. |
| `ratifact/informe.py`, `ratifact/informe_memoria.py` | `ratifact report`: agregados del log y los indicadores que salen de las memorias. |
| `ratifact/informe_flujo.py`, `ratifact/flujo_historial.py`, `ratifact/flujo_cifras.py` | Flujo de tareas de `ratifact report` y regla compartida de cálculo, unidad y redondeo: texto de la sección; lectura del historial de estados en git y conteo de commits tras `INDEX.md`; y cifras y formato por período. |
| `ratifact/panel_flujo.py`, `ratifact/panel_html_flujo.py`, `ratifact/panel_historial.py` | Vista `/flow` de `ratifact web` (datos por proyecto para 7/30/90 días y HTML estático sin colores bueno/malo) y caché en memoria del historial git por memoria, identificada por su último commit y compartida con `/` y `/tasks` (nunca se escribe en disco). |
| `ratifact/instalacion.py` | Inventario de solo lectura para doctor/upgrade: projects.json y sus claves, memorias (ubicación, esquema, git), integraciones, servidores en marcha y `.lock` tomados. |
| `ratifact/doctor.py` | `ratifact doctor`. |
| `ratifact/upgrade.py`, `ratifact/upgrade_aplicar.py` | `ratifact upgrade`: plan (sin cambios) y ejecución por pasos con vuelta atrás. |
| `ratifact/app.py` | Instancia FastMCP `mcp`, decoradores `herramienta`/`herramienta_async`, telemetría (`LOG_USO`, `_registrar_uso`) y `_ejecutar`. |
| `ratifact/config.py` | Rutas y configuración: `CONFIG` (projects.json, claves en español o inglés: `_valor`, `_clave_escritura`), `BASE_PROYECTOS`, `ErrorMemoria`, `_proyectos`, `_raiz`, `_mem`, ayudantes de repositorios, `_ruta_segura` y `_zonas_escritura`. |
| `ratifact/vocabulario.py` | Vocabulario del esquema v2 y su equivalente v1: carpetas, vistas, claves, estados por tipo y `_normalizar_estado` (parámetros en español o inglés); mapas del contrato v0 → v1 (`HERRAMIENTAS_V0`, `PARAMETROS_V0`, `PROMPTS_V0`, `MODOS_V0`). |
| `ratifact/esquema.py` | `VERSION_ESQUEMA`, `MIGRACIONES`, versión (`schema.json`; lectura de `esquema.json` solo para migrar v0/v1), resguardos de la migración (repo limpio, tag, commit, vuelta atrás), `_asegurar_esquema` (primer acceso) y `_bloqueo`. |
| `ratifact/migracion_v2.py` | Migración v1 → v2: carpetas, frontmatter, títulos, etiquetas de revisión y el informe del commit. |
| `ratifact/registros.py` | Frontmatter (lectura/escritura), `_escribir_atomico`, `_commit`, ids y slugs, idempotencia, `_regenerar_vistas`, `_resumen_tareas`, `_hoy`/`_ahora`. |
| `ratifact/catalogo.py` | Catálogo de la memoria derivado en cada llamada: `_catalogo`, resolución de ids de `read_document` (`_resolver_id`), registros de `list_documents` y coincidencias por id/título de `search` (id exacto y hasta 5 títulos al inicio de palabra) y el bloque de pendientes abiertos de `get_context` (`_bloque_pendientes`). Sin índice, caché ni watcher. |
| `ratifact/busqueda.py` | Respuesta de `search` con cuotas por sección: catálogo, luego memoria y código a partes iguales (lo que un lado no usa pasa al otro), y la línea final con lo omitido por sección. |
| `ratifact/listado.py` | Listado con profundidad adaptativa de `list_documents`: `_listado` (presupuesto `LIMITE_LISTADO_ENTRADAS`/`LIMITE_LISTADO_CARACTERES` en config). |
| `ratifact/plantillas.py` | `PLANTILLA_INSTRUCCIONES`, `PLANTILLA_AGENTES`, los dos textos del pre-mortem y `TEXTO_CIERRE`. |
| `ratifact/prompts.py` | Prompts `start` y `close` (antes `inicio` y `cierre`). |
| `ratifact/integraciones/` | Integraciones opcionales: `base.py` (descriptor `Integracion`, `FASES`), un módulo por integración (`codegraph.py`, `gentle_ai.py`, `engram.py`) y `registro.py` (`INTEGRACIONES`, detección en disco en cada llamada, guía para `get_context`/`create_task`/`update_task` y el parseo de `integraciones`). Agregar una = un módulo + registrarlo. Nunca llama a otros MCP. |
| `ratifact/herramientas/contexto_documentos.py` | `list_projects`, `get_context` y sus ayudas (`_aviso_indice`, `_cabecera`). |
| `ratifact/herramientas/contexto_busqueda.py` | `search`, `list_documents` y el recorrido de archivos del proyecto (`_archivos_proyecto`, `_listar`). |
| `ratifact/herramientas/documentos_edicion.py` | `read_document`, `create_document`, `update_document`, `update_index` y `_escribir_documento`. |
| `ratifact/herramientas/decisiones.py` | `propose_decision`, `accept_decision`, `review_proposals`, `decide_proposals`, `reject_decision`, `supersede_decision`. |
| `ratifact/herramientas/objetivos.py` | `add_objective`, `close_objective`. |
| `ratifact/herramientas/pendientes_sesiones.py` | `add_pending`, `classify_pending`, `close_pending`, `log_session`. |
| `ratifact/estructura.py` | Aviso de archivos de código de más de 500 líneas en `create_task` leyendo la rama principal con git sin tocar el árbol de trabajo. |
| `ratifact/linea_base.py` | Validación y lectura de `main_branch`/`size_baseline` por proyecto o repositorio, y comparación de línea base para `update_task(..., "in_review")`. |
| `ratifact/proyectos_aux.py` | Ayudantes de alta y actualización de proyectos: detección del comando de pruebas, instrucciones y validación de rutas. |
| `ratifact/herramientas/tareas.py`, `ratifact/herramientas/tareas_avisos.py` | `create_task`, `update_task`, `request_changes` (`_comando_pruebas`), guías y avisos de transición de tareas. |
| `ratifact/herramientas/tareas_brief.py` | `amend_task` y el armado del resumen de tarea que devuelve `read_document`. |
| `ratifact/herramientas/proyectos.py` | `project_instructions`, `register_project` (inicializa la memoria), `update_project`. |

`tests/contrato_herramientas.json` es la instantánea del contrato MCP (nombre, descripción y esquema de cada
herramienta y prompt); `tests/test_contrato.py` falla si cambia. Para regenerarla a propósito (descripciones normalizadas con `inspect.cleandoc` y formato fijo, así que
regenerar dos veces da los mismos bytes): `uv run --with pytest --with "mcp>=1.2,<2" python tests/test_contrato.py`.
`tests/contrato_herramientas_v0.json` es la
instantánea anterior al renombrado (v0, en español): la prueba comprueba que cada herramienta vieja tiene exactamente
una nueva y que `amend_task`/`classify_pending`/`add_objective`/`close_objective` son las únicas agregadas.
