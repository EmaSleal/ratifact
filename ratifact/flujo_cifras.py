"""Figures step of the task flow (Theory of Constraints, ADR-064): time spent per status, rework and current WIP of
one period, computed from an already read history (ratifact.flujo_historial). Returns data, never report text."""
from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter
from typing import NamedTuple

from ratifact.flujo_historial import LecturaFlujo

ESTADOS_FLUJO = ("todo", "in_progress", "in_review", "changes_requested")
ESTADOS_COLA = ("todo", "in_review", "changes_requested")  # only these compete for the mark; in_progress is execution


class CifraEstado(NamedTuple):
    estado: str
    tareas: int                     # measured tasks that spent time in this status
    mediana_h: float | None         # hours, unrounded; None without tasks
    promedio_h: float | None
    en_curso: int                   # of `tareas`, how many are still in this status


class CifrasFlujo(NamedTuple):
    lectura: str                        # LEIDO, SIN_GIT or FALLO_GIT: how the history was read
    medidas: int
    sin_datos: int
    retrabajo: int                      # measured tasks that went through changes_requested
    estados: tuple[CifraEstado, ...]    # one per ESTADOS_FLUJO, in that order
    wip: dict[str, int]                 # tasks currently in each of ESTADOS_FLUJO, whatever the period
    mayor_espera: str | None            # queue status with the longest median ("longest wait" mark)


def _medir_tarea(estados: list[tuple[dt.datetime, str]],
                 ahora: dt.datetime) -> tuple[dict[str, float], str | None, bool]:
    """Sum stay durations (in hours) per active status for a task with >= 1 status transition."""
    horas: dict[str, float] = {}
    for (ts_ini, estado), (ts_fin, _) in zip(estados, estados[1:]):
        if estado in ESTADOS_FLUJO:
            horas[estado] = horas.get(estado, 0.0) + max(0.0, (ts_fin - ts_ini).total_seconds() / 3600)
    ts_ult, estado_ult = estados[-1]
    en_curso = estado_ult if estado_ult in ESTADOS_FLUJO else None
    if en_curso is not None:
        horas[en_curso] = horas.get(en_curso, 0.0) + max(0.0, (ahora - ts_ult).total_seconds() / 3600)
    return horas, en_curso, any(e == "changes_requested" for _, e in estados)


def _fecha_en_periodo(meta: dict, desde: dt.datetime) -> bool:
    for clave in ("updated", "created", "date"):
        valor = str(meta.get(clave) or "")[:10]
        if valor:
            try:
                return dt.date.fromisoformat(valor) >= desde.date()
            except ValueError:
                continue
    return True


def formatear_tiempos(cifra: CifraEstado) -> tuple[str, str]:
    """(median, mean) with the shared unit and rounding rule: days when median > 48 h, else hours, 1 decimal."""
    if not cifra.tareas or cifra.mediana_h is None or cifra.promedio_h is None:
        return "—", "—"
    escala, unidad = (24.0, "d") if cifra.mediana_h > 48.0 else (1.0, "h")
    return f"{cifra.mediana_h / escala:.1f} {unidad}", f"{cifra.promedio_h / escala:.1f} {unidad}"


def formatear_retrabajo(retrabajo: int, medidas: int, vacio: str = "—") -> str:
    """Rework with its base ("3 of 22, 14 %"), or `vacio` when there are no measured tasks."""
    if not medidas:
        return vacio
    return f"{retrabajo} of {medidas}, {retrabajo / medidas * 100:.0f} %"


def _cifra(estado: str, valores: list[float], en_curso: int) -> CifraEstado:
    if not valores:
        return CifraEstado(estado, 0, None, None, en_curso)
    return CifraEstado(estado, len(valores), statistics.median(valores), sum(valores) / len(valores), en_curso)


def calcular(lectura: LecturaFlujo, desde: dt.datetime, ahora: dt.datetime) -> CifrasFlujo:
    """Figures of the period starting at `desde`, with ongoing stays measured up to `ahora` (both tz-aware). A task
    without enough history counts in `sin_datos` and not in the durations."""
    duraciones: dict[str, list[float]] = {e: [] for e in ESTADOS_FLUJO}
    en_curso_por: Counter[str] = Counter()
    wip: Counter[str] = Counter()
    medidas = retrabajo = sin_datos = 0
    for meta, revs, estados in lectura.tareas:
        wip[meta.get("status", "")] += 1
        if revs is None:
            sin_datos += 1
            continue
        if not revs:
            sin_datos += _fecha_en_periodo(meta, desde)
            continue
        if not estados:
            sin_datos += any(t >= desde for t, _ in revs)
            continue
        if not any(t >= desde for t, _ in estados):
            continue
        if len(estados) < 2:
            sin_datos += 1
            continue
        horas, en_curso, tuvo_retrabajo = _medir_tarea(estados, ahora)
        medidas, retrabajo = medidas + 1, retrabajo + tuvo_retrabajo
        for e, h in horas.items():
            duraciones[e].append(h)
        if en_curso:
            en_curso_por[en_curso] += 1

    por_estado = tuple(_cifra(e, duraciones[e], en_curso_por[e]) for e in ESTADOS_FLUJO)
    cola = {c.estado: c.mediana_h for c in por_estado if c.estado in ESTADOS_COLA and c.tareas}
    mayor = max(cola, key=cola.__getitem__) if cola and max(cola.values()) > 0 else None
    return CifrasFlujo(lectura.estado, medidas, sin_datos, retrabajo, por_estado,
                       {e: wip[e] for e in ESTADOS_FLUJO}, mayor)
