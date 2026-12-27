"""Reading a memory's history and computing one period's figures, apart from the report text (ADR-064): one read
serves any number of periods."""
from __future__ import annotations

import datetime as dt
import subprocess

import pytest
from test_flujo_texto import WIP_MIXTA, _fallar, _memoria_mixta, _suelta
from test_informe_flujo import AHORA, _commit_tarea, _init_mem


def _desde(dias: int) -> dt.datetime:
    return AHORA - dt.timedelta(days=dias)


def test_historial_leido_da_datos_con_nombre(entorno):
    from ratifact import flujo_cifras, flujo_historial
    cifras = flujo_cifras.calcular(flujo_historial.leer_flujo(_memoria_mixta(entorno["tmp"] / "mem")), _desde(14),
                                   AHORA)
    assert cifras == flujo_cifras.CifrasFlujo(
        lectura=flujo_historial.LEIDO, medidas=1, sin_datos=1, retrabajo=0,
        estados=(flujo_cifras.CifraEstado("todo", 1, 3.0, 3.0, 0),
                 flujo_cifras.CifraEstado("in_progress", 0, None, None, 0),
                 flujo_cifras.CifraEstado("in_review", 0, None, None, 0),
                 flujo_cifras.CifraEstado("changes_requested", 0, None, None, 0)),
        wip={"todo": 1, "in_progress": 0, "in_review": 1, "changes_requested": 0}, mayor_espera="todo")


def test_horas_sin_redondear_retrabajo_y_en_curso(entorno):
    from ratifact import flujo_cifras, flujo_historial
    mem = _init_mem(entorno["tmp"] / "mem")
    _commit_tarea(mem, "tasks/T-001.md", "changes_requested", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001.md", "merged", "2026-06-05T04:20:00Z")          # 100 h 20 min
    _commit_tarea(mem, "tasks/T-002.md", "todo", "2026-06-10T11:00:00Z")
    _commit_tarea(mem, "tasks/T-002.md", "in_progress", "2026-06-10T11:10:00Z")     # 50 min ongoing
    cifras = flujo_cifras.calcular(flujo_historial.leer_flujo(mem), _desde(14), AHORA)
    por = {c.estado: c for c in cifras.estados}
    assert por["changes_requested"].mediana_h == por["changes_requested"].promedio_h == 361200 / 3600
    assert por["todo"].mediana_h == 600 / 3600
    assert (por["in_progress"].promedio_h, por["in_progress"].en_curso) == (3000 / 3600, 1)
    assert (cifras.medidas, cifras.retrabajo, cifras.mayor_espera) == (2, 1, "changes_requested")


def test_memoria_sin_git(entorno):
    from ratifact import flujo_cifras, flujo_historial
    mem = entorno["tmp"] / "mem"
    _suelta(mem, "T-001", "todo", "2026-01-01")
    lectura = flujo_historial.leer_flujo(mem)
    cifras = flujo_cifras.calcular(lectura, _desde(14), AHORA)
    assert lectura.estado == cifras.lectura == flujo_historial.SIN_GIT
    assert (cifras.medidas, cifras.sin_datos, cifras.wip["todo"]) == (0, 1, 1)
    assert flujo_historial.leer_flujo(entorno["tmp"] / "no-existe").estado == flujo_historial.SIN_GIT


@pytest.mark.parametrize("subcomando,sin_datos", [("log", 4), ("cat-file", 2)])
def test_fallo_al_leer_git(entorno, monkeypatch, subcomando, sin_datos):
    from ratifact import flujo_cifras, flujo_historial
    mem = _memoria_mixta(entorno["tmp"] / "mem")
    _fallar(monkeypatch, subcomando)
    cifras = flujo_cifras.calcular(flujo_historial.leer_flujo(mem), _desde(14), AHORA)
    assert cifras.lectura == flujo_historial.FALLO_GIT
    assert (cifras.medidas, cifras.sin_datos) == (0, sin_datos)
    assert " · ".join(f"{e} {n}" for e, n in cifras.wip.items()) == WIP_MIXTA


def test_varios_periodos_no_lanzan_mas_procesos_de_git(entorno, monkeypatch):
    from ratifact import flujo_cifras, flujo_historial
    mem = _memoria_mixta(entorno["tmp"] / "mem")
    llamadas = []
    original = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **k: llamadas.append(cmd) or original(cmd, *a, **k))

    def procesos(periodos: tuple[int, ...]) -> tuple[int, list]:
        llamadas.clear()
        lectura = flujo_historial.leer_flujo(mem)
        cifras = [flujo_cifras.calcular(lectura, _desde(d), AHORA) for d in periodos]
        return len(llamadas), cifras

    uno, _ = procesos((7,))
    tres, cifras = procesos((7, 30, 90))
    assert uno == tres == 2     # one `git log` and one `git cat-file`
    assert [(c.medidas, c.sin_datos) for c in cifras] == [(0, 1), (1, 1), (2, 1)]


def test_sin_tareas_no_lanza_git(entorno, monkeypatch):
    from ratifact import flujo_historial
    mem = _init_mem(entorno["tmp"] / "mem")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("git was run"))
    lectura = flujo_historial.leer_flujo(mem)
    assert (lectura.estado, lectura.tareas) == (flujo_historial.LEIDO, ())
