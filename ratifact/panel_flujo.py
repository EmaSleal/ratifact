"""Data of the `/flow` view of `ratifact web`: time per status, rework, current WIP and task/decision commits
since the last INDEX.md update for every registered project over 7, 30 or 90 days. Uses the shared calculation of
`ratifact.flujo_cifras` and the in-memory git history cache of `ratifact.panel_historial`; task files on disk are
read on every call so uncommitted status changes show up in WIP immediately."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from pathlib import Path
from typing import NamedTuple

from ratifact import flujo_cifras, flujo_historial, panel_historial, registros
from ratifact.flujo_cifras import CifrasFlujo
from ratifact.flujo_historial import LEIDO, LecturaFlujo, TareaLeida
from ratifact.panel_datos import Lectura, _dentro, leer_todo

PERIODOS = (7, 30, 90)
PERIODO_POR_DEFECTO = 30
_MAX_HILOS = 8


class ProyectoFlujo(NamedTuple):
    proyecto: str
    cifras: CifrasFlujo | None          # None when memory or git history could not be read
    commits_desde_index: int | None     # None if INDEX.md was never committed (or project not read)
    motivo: str = ""                    # non-empty when the project or its history could not be read
    total_tareas: int = 0               # task files currently on disk


class VistaFlujo(NamedTuple):
    dias: int
    proyectos: list[ProyectoFlujo]
    error_config: str = ""


def _con_tz(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.astimezone()


def _proyecto(nombre: str, mem: Path, desde_tz: dt.datetime, ahora_tz: dt.datetime) -> ProyectoFlujo:
    res = panel_historial.leer_historial(mem)
    if res.historial is None:
        return ProyectoFlujo(nombre, None, None, res.estado)
    try:
        actuales = flujo_historial.tareas_en_disco(mem, lambda a: _dentro(mem, a))
    except UnicodeDecodeError:
        return ProyectoFlujo(nombre, None, None, "a task file is not valid UTF-8")
    except OSError as e:
        return ProyectoFlujo(nombre, None, None, f"task files could not be read ({type(e).__name__})")
    h = res.historial
    tareas = tuple(TareaLeida(meta, list(h.revisiones.get(rel, ())), list(h.estados.get(rel, ())))
                   for rel, meta in actuales)
    cifras = flujo_cifras.calcular(LecturaFlujo(LEIDO, tareas), desde_tz, ahora_tz)
    return ProyectoFlujo(nombre, cifras, h.commits_desde_index, "", len(actuales))


def vista(dias: int = PERIODO_POR_DEFECTO, ahora: dt.datetime | None = None,
          lectura: Lectura | None = None) -> VistaFlujo:
    """Flow view across every registered project for `dias` days (7, 30 or 90), using `lectura` if already read."""
    lectura = lectura or leer_todo()
    if lectura.error_config:
        return VistaFlujo(dias, [], lectura.error_config)
    base = registros._ahora() if ahora is None else ahora
    ahora_tz = _con_tz(base)
    desde_tz = _con_tz(base - dt.timedelta(days=dias))

    items = list(lectura.datos.items())
    if len(items) > 1:
        with ThreadPoolExecutor(max_workers=min(_MAX_HILOS, len(items))) as pool:
            leidos = list(pool.map(lambda kv: _proyecto(kv[0], kv[1][0], desde_tz, ahora_tz), items))
    else:
        leidos = [_proyecto(n, mem, desde_tz, ahora_tz) for n, (mem, _) in items]

    fallos = [ProyectoFlujo(a.proyecto, None, None, a.motivo) for a in lectura.avisos]
    proyectos = sorted([*leidos, *fallos], key=lambda p: (p.proyecto.casefold(), p.proyecto))
    return VistaFlujo(dias, proyectos)
