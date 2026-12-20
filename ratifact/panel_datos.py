"""Data of the `ratifact web` inbox: what waits for the user in every registered project (proposed decisions, tasks
in review and waiting items whose review date has passed). Read-only and computed on every call (no cache, no
index): it never migrates a memory, takes the write lock or writes telemetry. A project that cannot be read is
reported with its reason instead of looking empty."""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import NamedTuple

from ratifact import catalogo, config, esquema, registros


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


def bandeja(hoy: _dt.date | None = None) -> Bandeja:
    """Inbox across every project of projects.json, read now from disk."""
    proyectos = _proyectos_config()
    if isinstance(proyectos, str):
        return _vacia(proyectos)
    hoy = hoy or registros._ahora().date()
    salida = Bandeja([], [], [], [], "", len(proyectos))
    for nombre in sorted(proyectos):
        mem, motivo = _problema_memoria(nombre)
        if mem is None:
            salida.avisos.append(Aviso(nombre, motivo))
            continue
        try:
            filas = {p: catalogo._registros_de(mem, p) for p in ("ADR", "T", "P")}
        except UnicodeDecodeError:
            archivo = _archivo_ilegible(mem)
            salida.avisos.append(Aviso(nombre, "a record is not valid UTF-8"
                                       + (f" ({archivo})" if archivo else "") + "; its records are not shown"))
            continue
        except OSError as e:
            salida.avisos.append(Aviso(nombre, f"the memory could not be read ({type(e).__name__}); "
                                               "its records are not shown"))
            continue
        salida.decisiones.extend(Fila(nombre, r.id, r.titulo, r.fecha) for r in filas["ADR"]
                                 if r.estado == "proposed")
        salida.tareas.extend(Fila(nombre, r.id, r.titulo, r.fecha) for r in filas["T"] if r.estado == "in_review")
        salida.pendientes.extend(Fila(nombre, r.id, r.titulo, r.review) for r in filas["P"]
                                 if r.estado == "open" and r.kind == "waiting"
                                 and catalogo._revision_vencida(r.review, hoy))
    return salida
