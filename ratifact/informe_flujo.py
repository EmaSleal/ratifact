"""Task flow section of `ratifact report` (ADR-064): the text of each project's figures. The history is read by
ratifact.flujo_historial and the figures are computed by ratifact.flujo_cifras. Never modifies any memory or
`get_context`."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from ratifact.flujo_cifras import CifraEstado, CifrasFlujo, calcular
from ratifact.flujo_historial import leer_flujo
from ratifact.informe_memoria import _memoria, _porcentaje, ruta_config
from ratifact.plurales import contar

NOTA = ('Note: "longest wait" compares only queue statuses (todo, in_review, changes_requested); in_progress is '
        'execution, not wait. It is informative, not a verdict — the longest queue usually forms in front of the '
        'constraint.')


def _ahora() -> dt.datetime:
    """Current UTC time; monkeypatched in tests for deterministic ongoing durations."""
    return dt.datetime.now(dt.timezone.utc)


def _con_tz(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.astimezone()


def _formatear_estado(cifra: CifraEstado, es_mayor: bool) -> str:
    if not cifra.tareas:
        return f"    {cifra.estado:<19}— · 0 tasks"
    med, prom = cifra.mediana_h, cifra.promedio_h
    escala, unidad = (24.0, "d") if med > 48.0 else (1.0, "h")
    cuenta = contar(cifra.tareas, "task") + (f" ({cifra.en_curso} ongoing)" if cifra.en_curso else "")
    marca = "  ← longest wait" if es_mayor else ""
    return (f"    {cifra.estado:<19}median {med / escala:.1f} {unidad} · mean {prom / escala:.1f} {unidad} · "
            f"{cuenta}{marca}")


def _proyecto(nombre: str, cifras: CifrasFlujo) -> list[str]:
    medidas, retrabajo, wip = cifras.medidas, cifras.retrabajo, cifras.wip
    if not medidas and not cifras.sin_datos and not sum(wip.values()):
        return []
    return [f"  {nombre}: {contar(medidas, 'measured task')} · no data: {cifras.sin_datos}",
            *(_formatear_estado(c, c.estado == cifras.mayor_espera) for c in cifras.estados),
            f"    rework: {f'{retrabajo} of {medidas}, {_porcentaje(retrabajo, medidas)}' if medidas else '—'}",
            "    WIP: " + " · ".join(f"{e} {n}" for e, n in wip.items())]


def seccion(desde: dt.datetime, proyecto: str | None, *, ahora: dt.datetime | None = None) -> list[str]:
    """Lines of the Task flow section (without its title). `desde` may be naive local time or tz-aware."""
    config = ruta_config()
    try:
        proyectos = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"- no configuration ({config})"]
    desde_tz, ahora_tz = _con_tz(desde), (_con_tz(ahora) if ahora is not None else _ahora())
    lineas: list[str] = []
    for nombre, p in proyectos.items():
        if proyecto and nombre != proyecto or not isinstance(p, dict):
            continue
        lineas += _proyecto(nombre, calcular(leer_flujo(_memoria(nombre, p)), desde_tz, ahora_tz))
    return (lineas + [f"  {NOTA}"]) if lineas else ["  no tasks in the period"]
