"""Home page data of `ratifact web` beyond the inbox: next actions (open actionable items), active objectives with
their linked tasks and the last change of every project's memory. Read-only, computed on every call (no cache, no
index). Projects that cannot be read are left out of the first two (the page warns about them); the activity
list covers every registered project."""
from __future__ import annotations

import datetime as _dt
import subprocess
from pathlib import Path
from typing import NamedTuple

from ratifact import config, flujo_historial
from ratifact.panel_datos import SIN_DATO, Lectura, leer_todo, texto_desde
from ratifact.registros import _clave_id, _normalizar_id

TOPE_ACCIONES = 3       # open actionable items shown per project; the rest is counted and linked


class Accion(NamedTuple):
    id: str
    titulo: str
    siguiente: str


class AccionesProyecto(NamedTuple):
    proyecto: str
    filas: list[Accion]     # at most TOPE_ACCIONES, highest id first
    total: int


class Objetivo(NamedTuple):
    proyecto: str
    id: str
    titulo: str
    metrica: str
    abiertas: int
    merged: int
    descartadas: int


class Actividad(NamedTuple):
    proyecto: str
    fecha: str      # "<date> · <n> days" or SIN_DATO
    asunto: str     # subject of the last commit, "" without data


class Resumen(NamedTuple):
    acciones: list[AccionesProyecto]
    objetivos: list[Objetivo]
    actividad: list[Actividad]

    @property
    def total_acciones(self) -> int:
        return sum(a.total for a in self.acciones)


def _ultimo_cambio(nombre: str) -> tuple[_dt.datetime, str] | None:
    """(commit date, subject) of the last commit of the project's memory, or None without git, without commits or
    with a damaged repository. Asks git for that single commit only."""
    try:
        mem = config._mem(nombre)
        if not (mem / ".git").exists():
            return None
        r = subprocess.run(["git", "--no-optional-locks", "-C", str(mem), "log", "-1", "--format=%cI%x09%s"],
                           capture_output=True, timeout=10)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        fecha, _, asunto = r.stdout.decode("utf-8", "replace").rstrip("\n").partition("\t")
        return flujo_historial._parse_iso(fecha), asunto
    except Exception:       # git missing, damaged or slow: "no data", never an error on the page
        return None


def _actividad(proyectos: list[str], hoy: _dt.date) -> list[Actividad]:
    """One row per project: most recent change first, projects without data last (by name)."""
    cambios = {n: _ultimo_cambio(n) for n in proyectos}
    orden = sorted(proyectos, key=lambda n: (cambios[n] is None, -(cambios[n][0].timestamp() if cambios[n] else 0), n))
    return [Actividad(n, SIN_DATO, "") if cambios[n] is None
            else Actividad(n, texto_desde(cambios[n][0].astimezone().date(), hoy), cambios[n][1]) for n in orden]


def resumen(hoy: _dt.date, lectura: Lectura | None = None) -> Resumen:
    lectura = lectura or leer_todo()
    if lectura.error_config:
        return Resumen([], [], [])
    acciones: list[AccionesProyecto] = []
    objetivos: list[Objetivo] = []
    for nombre, (_, filas) in lectura.datos.items():
        abiertas = sorted((r for r in filas["P"] if r.estado == "open" and r.kind == "actionable"),
                          key=lambda r: _clave_id(r.id), reverse=True)
        if abiertas:
            acciones.append(AccionesProyecto(
                nombre, [Accion(r.id, r.titulo, r.next) for r in abiertas[:TOPE_ACCIONES]], len(abiertas)))
        for o in filas["OBJ"]:
            if o.estado != "active":
                continue
            estados = [t.estado for t in filas["T"] if t.objective and _normalizar_id(t.objective) == o.id]
            objetivos.append(Objetivo(nombre, o.id, o.titulo, o.metric,
                                      sum(e not in ("merged", "discarded") for e in estados),
                                      estados.count("merged"), estados.count("discarded")))
    nombres = sorted([*lectura.datos, *(a.proyecto for a in lectura.avisos)])
    return Resumen(acciones, objetivos, _actividad(nombres, hoy))
