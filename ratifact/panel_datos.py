"""Data of the `ratifact web` inbox: what waits for the user in every registered project (proposed decisions, tasks
in review and waiting items whose review date has passed). Read-only and computed on every call (no cache, no
index): it never migrates a memory, takes the write lock or writes telemetry. A project that cannot be read is
reported with its reason instead of looking empty. For a task in review it shows since when it waits, from the
memory's git history (read-only); without a usable history it says "no data"."""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import NamedTuple

from ratifact import catalogo, config, esquema, flujo_historial, registros
from ratifact.plurales import contar

SIN_DATO = "no data"


class Fila(NamedTuple):
    proyecto: str
    id: str
    titulo: str
    fecha: str


class Aviso(NamedTuple):
    proyecto: str
    motivo: str


class Bandeja(NamedTuple):
    decisiones: list[Fila]
    tareas: list[Fila]
    pendientes: list[Fila]
    avisos: list[Aviso]
    error_config: str = ""   # projects.json missing or invalid: nothing else could be read
    proyectos: int = 0


def _vacia(error: str) -> Bandeja:
    return Bandeja([], [], [], [], error)


def _proyectos_config() -> dict | str:
    """Projects of projects.json, or the message to show when it cannot be read."""
    ruta = config.CONFIG
    if not ruta.is_file():
        return f"No configuration file found at {ruta}. Register a project from a client first."
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        return f"The configuration file {ruta} could not be read ({type(e).__name__}); fix it and reload the page."
    if not isinstance(datos, dict):
        return f"The configuration file {ruta} is not a JSON object; fix it and reload the page."
    return datos


def _archivo_ilegible(mem: Path) -> str:
    """First record file of the memory that is not valid UTF-8 (relative to the memory), or ""."""
    for prefijo, (carpeta, _) in catalogo.TIPOS.items():
        d = mem / carpeta
        for p in sorted(d.glob(f"{prefijo}-*.md")) if d.is_dir() else []:
            try:
                p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return f"{carpeta}/{p.name}"
    return ""


def _problema_memoria(nombre: str) -> tuple[Path | None, str]:
    """Memory folder of the project and "" if it can be read; otherwise (None, reason)."""
    try:
        mem = config._mem(nombre)
    except config.ErrorMemoria as e:
        return None, str(e)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return None, f"invalid configuration entry ({type(e).__name__})"
    if not mem.is_dir():
        return None, "memory folder not found"
    try:
        version = esquema._version_esquema(mem)
    except (config.ErrorMemoria, OSError):
        return None, "schema file is damaged; check it with git log in the memory"
    if version < esquema.VERSION_ESQUEMA:
        return None, (f"memory schema v{version} is pending migration (not migrated here: open the project "
                      "from a client to migrate it)")
    if version > esquema.VERSION_ESQUEMA:
        return None, (f"memory schema v{version} is newer than this ratifact supports "
                      f"(v{esquema.VERSION_ESQUEMA}); upgrade ratifact")
    return mem, ""


def _dentro(mem: Path, ruta: Path) -> bool:
    """True if `ruta`, with every link resolved, stays inside the memory folder."""
    try:
        return ruta.resolve().is_relative_to(mem.resolve())
    except (OSError, RuntimeError):
        return False


def _archivo(mem: Path, r: catalogo.Registro) -> Path:
    """File of a catalog entry inside the memory (its `ruta` is relative to the project: ".project/<folder>/…")."""
    return mem / r.ruta.split("/", 1)[1]


def _leer_proyecto(nombre: str, prefijos: tuple[str, ...]) -> tuple[Path | None, dict, str]:
    """(memory, catalog entries per prefix, "") of a readable project, or (None, {}, reason) with the same reason
    the inbox shows. Entries whose file is a link pointing outside the memory are left out."""
    mem, motivo = _problema_memoria(nombre)
    if mem is None:
        return None, {}, motivo
    try:
        filas = {p: [r for r in catalogo._registros_de(mem, p) if _dentro(mem, _archivo(mem, r))] for p in prefijos}
    except UnicodeDecodeError:
        archivo = _archivo_ilegible(mem)
        return None, {}, ("a record is not valid UTF-8" + (f" ({archivo})" if archivo else "")
                          + "; its records are not shown")
    except OSError as e:
        return None, {}, f"the memory could not be read ({type(e).__name__}); its records are not shown"
    return mem, filas, ""


def desde_estado(mem: Path, tareas: list[catalogo.Registro]) -> dict[str, _dt.date | None]:
    """For each task: the day its current status stretch started in the memory's git history (consecutive
    revisions that keep the status count from the first one), or None when the history cannot tell (no git,
    unreadable history, or its last status differs from the one in the file)."""
    try:
        historia = flujo_historial._historial_git(mem)
        if historia is None:
            return {r.id: None for r in tareas}
        revisiones = {r.id: historia.get(r.ruta.split("/", 1)[1], []) for r in tareas}
        blobs = flujo_historial._leer_blobs(mem, {sha for revs in revisiones.values() for _, sha in revs}) or {}
    except Exception:       # an unreadable history is "no data", never an error on the page
        return {r.id: None for r in tareas}
    salida: dict[str, _dt.date | None] = {}
    for r in tareas:
        estados = flujo_historial._linea_estados(revisiones[r.id], blobs)
        salida[r.id] = estados[-1][0].astimezone().date() if estados and estados[-1][1] == r.estado else None
    return salida


def texto_desde(dia: _dt.date | None, hoy: _dt.date) -> str:
    """"<date> · <n> days" for a start day, or SIN_DATO."""
    return SIN_DATO if dia is None else f"{dia.isoformat()} · {contar(max((hoy - dia).days, 0), 'day')}"


PREFIJOS = ("ADR", "OBJ", "T", "P")     # every record kind the home page and /tasks use, read once per request


class Lectura(NamedTuple):
    """One read of every registered project: what the inbox, the home summary and /tasks are built from."""
    datos: dict[str, tuple[Path, dict]]     # readable projects: name -> (memory, {prefix: entries})
    avisos: list[Aviso]                     # projects that could not be read, with the reason
    total: int = 0                          # registered projects
    error_config: str = ""


def leer_todo() -> Lectura:
    """Read the records of every project once. A record that cannot be read of any kind makes the whole project
    "not read", so no section can show it as up to date."""
    proyectos = _proyectos_config()
    if isinstance(proyectos, str):
        return Lectura({}, [], 0, proyectos)
    datos: dict[str, tuple[Path, dict]] = {}
    avisos: list[Aviso] = []
    for nombre in sorted(proyectos):
        mem, filas, motivo = _leer_proyecto(nombre, PREFIJOS)
        if mem is None:
            avisos.append(Aviso(nombre, motivo))
        else:
            datos[nombre] = (mem, filas)
    return Lectura(datos, avisos, len(proyectos))


def esperan(filas: dict, hoy: _dt.date) -> tuple[list, list, list]:
    """What waits for the user in one project, the single membership rule of the inbox groups and of the sidebar
    counts: (proposed decisions, tasks in review, waiting items whose review date has passed)."""
    return ([r for r in filas["ADR"] if r.estado == "proposed"],
            [r for r in filas["T"] if r.estado == "in_review"],
            [r for r in filas["P"] if r.estado == "open" and r.kind == "waiting"
             and catalogo._revision_vencida(r.review, hoy)])


def de_lectura(lectura: Lectura, nombre: str) -> tuple[Path | None, dict, str] | None:
    """The same triple as `_leer_proyecto` for a project already read in `lectura`, or None if it is not in it."""
    if nombre in lectura.datos:
        return (*lectura.datos[nombre], "")
    motivo = next((a.motivo for a in lectura.avisos if a.proyecto == nombre), None)
    return None if motivo is None else (None, {}, motivo)


def bandeja(hoy: _dt.date | None = None, lectura: Lectura | None = None) -> Bandeja:
    """Inbox across every project of projects.json, read now from disk (or from `lectura`, already read)."""
    lectura = lectura or leer_todo()
    if lectura.error_config:
        return _vacia(lectura.error_config)
    hoy = hoy or registros._ahora().date()
    salida = Bandeja([], [], [], list(lectura.avisos), "", lectura.total)
    for nombre, (mem, filas) in lectura.datos.items():
        decisiones, en_revision, pendientes = esperan(filas, hoy)
        salida.decisiones.extend(Fila(nombre, r.id, r.titulo, r.fecha) for r in decisiones)
        desde = desde_estado(mem, en_revision) if en_revision else {}
        salida.tareas.extend(Fila(nombre, r.id, r.titulo, texto_desde(desde[r.id], hoy)) for r in en_revision)
        salida.pendientes.extend(Fila(nombre, r.id, r.titulo, r.review) for r in pendientes)
    return salida
