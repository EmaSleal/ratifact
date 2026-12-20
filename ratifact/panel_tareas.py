"""Data of the `/tasks` view of `ratifact web`: open tasks of every project grouped by status, with since when each
one is in that status (same rule as "Waiting since" in the inbox). Read-only, computed on every call."""
from __future__ import annotations

import datetime as _dt
from typing import NamedTuple

from ratifact import registros
from ratifact.panel_datos import Aviso, _leer_proyecto, _proyectos_config, desde_estado, texto_desde
from ratifact.registros import _clave_id

ESTADOS_ABIERTOS = ("todo", "in_progress", "in_review", "changes_requested", "failed")
CERRADAS = ("merged", "discarded")
OTROS = "other"     # key of the group of tasks whose status is none of the above


class FilaTarea(NamedTuple):
    proyecto: str
    id: str
    titulo: str
    estado: str
    desde: str


class VistaTareas(NamedTuple):
    grupos: list[tuple[str, list[FilaTarea]]]   # ESTADOS_ABIERTOS in order, then OTROS if any
    proyectos: list[str]                        # projects with open tasks (for the filter links)
    avisos: list[Aviso]
    filtro: str = ""
    error_config: str = ""


def vista(filtro: str = "", hoy: _dt.date | None = None) -> VistaTareas | None:
    """Open tasks of every project (or of `filtro` only), or None if `filtro` is not a registered project."""
    proyectos = _proyectos_config()
    if isinstance(proyectos, str):
        return None if filtro else VistaTareas([], [], [], "", proyectos)
    if filtro and filtro not in proyectos:
        return None
    hoy = hoy or registros._ahora().date()
    avisos: list[Aviso] = []
    con_tareas: list[str] = []
    filas: list[tuple[FilaTarea, _dt.date | None]] = []
    for nombre in sorted(proyectos):
        # same records as the inbox reads, so a project is "not read" here exactly when it is there
        mem, datos, motivo = _leer_proyecto(nombre, ("ADR", "T", "P"))
        if mem is None:
            if not filtro or nombre == filtro:
                avisos.append(Aviso(nombre, motivo))
            continue
        abiertas = [r for r in datos["T"] if r.estado not in CERRADAS]
        if not abiertas:
            continue
        con_tareas.append(nombre)
        if filtro and nombre != filtro:
            continue
        desde = desde_estado(mem, abiertas)
        filas.extend((FilaTarea(nombre, r.id, r.titulo, r.estado, texto_desde(desde[r.id], hoy)), desde[r.id])
                     for r in abiertas)
    grupos = []
    for estado in (*ESTADOS_ABIERTOS, OTROS):
        grupo = [f for f in filas if (f[0].estado if f[0].estado in ESTADOS_ABIERTOS else OTROS) == estado]
        grupo.sort(key=lambda f: (f[1] is None, f[1] or _dt.date.min, f[0].proyecto, _clave_id(f[0].id)))
        if grupo or estado != OTROS:
            grupos.append((estado, [f[0] for f in grupo]))
    return VistaTareas(grupos, con_tareas, avisos, filtro)
