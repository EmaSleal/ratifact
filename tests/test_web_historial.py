"""In-memory git history cache of `ratifact web` (criteria 9, 10, 11, 12, 13): keyed by HEAD commit, zero
`git log` / `git cat-file` re-runs on cache hit (even across periods), uncommitted task status changes visible in
WIP, invalidation on new commit / amend / reset, failed reads never cached, thread safety under concurrent loads,
and shared cache with `/` and `/tasks`."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import re
import subprocess
from pathlib import Path

import pytest

from ratifact import panel_historial, registros
from test_informe_flujo import AHORA, _commit_tarea
from web_comun import _commit, _foto, _pedir, _proyecto_git, _registro, hoy, puerto, sano  # noqa: F401


@pytest.fixture(autouse=True)
def _limpiar():
    panel_historial.limpiar_cache()
    yield
    panel_historial.limpiar_cache()


def _proyecto_con_tareas(entorno, monkeypatch, nombre: str = "demo") -> Path:
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    mem = _proyecto_git(entorno, nombre)
    _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-08T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_progress", "2026-06-08T04:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_review", "2026-06-08T06:00:00Z")
    _commit_tarea(mem, "tasks/T-002-b.md", "todo", "2026-06-09T00:00:00Z")
    return mem


def _contar_git(monkeypatch):
    """Record every git subcommand launched via subprocess.run."""
    llamadas: list[list[str]] = []
    real = subprocess.run

    def run(cmd, *a, **k):
        if cmd and cmd[0] == "git":
            llamadas.append(list(cmd))
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)
    return llamadas


def _pesados(llamadas: list[list[str]]) -> list[list[str]]:
    """`git log` (full history, not `-1`) and `git cat-file` calls."""
    return [c for c in llamadas if ("cat-file" in c) or ("log" in c and "-1" not in c)]


# ───────────────────────── criterion 9: cached by HEAD + live disk WIP ─────────────────────────

def test_mismo_commit_no_relanza_git_log_ni_cat_file_ni_al_cambiar_periodo(entorno, srv, puerto, monkeypatch):
    mem = _proyecto_con_tareas(entorno, monkeypatch)
    llamadas = _contar_git(monkeypatch)

    assert _pedir(puerto, ruta="/flow")[0] == 200
    assert len(_pesados(llamadas)) == 2     # 1 git log + 1 git cat-file on cold load

    llamadas.clear()
    for ruta in ("/flow", "/flow?days=7", "/flow?days=30", "/flow?days=90"):
        assert _pedir(puerto, ruta=ruta)[0] == 200
    assert _pesados(llamadas) == []         # 0 git log, 0 git cat-file on warm cache

    # Uncommitted status edit on disk is reflected immediately in WIP without re-running git log/cat-file
    _registro(mem, "tasks", "T-002-b.md", {"id": "T-002", "title": "Task", "status": "in_progress"})
    llamadas.clear()
    _, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert _pesados(llamadas) == []
    assert "WIP:</strong> todo 0 &middot; in_progress 1 &middot; in_review 1 &middot; changes_requested 0" in cuerpo


# ───────────────────────── criterion 10: commit, amend, reset, failed read not cached ─────────────────────────

def test_commit_nuevo_invalida_cache(entorno, srv, puerto, monkeypatch):
    mem = _proyecto_con_tareas(entorno, monkeypatch)
    _, _, antes = _pedir(puerto, ruta="/flow")
    assert "1 measured task" in antes

    _commit_tarea(mem, "tasks/T-002-b.md", "merged", "2026-06-09T05:00:00Z")
    _, _, despues = _pedir(puerto, ruta="/flow")
    assert "2 measured tasks" in despues


def test_commit_amend_invalida_cache(entorno, srv, puerto, monkeypatch):
    mem = _proyecto_con_tareas(entorno, monkeypatch)
    _commit_tarea(mem, "tasks/T-002-b.md", "merged", "2026-06-09T04:00:00Z")   # 4h in todo (same as T-001)
    _, _, antes = _pedir(puerto, ruta="/flow")
    assert "Median: </span>4.0 h" in antes

    # Amend the last commit to 10 hours later (so T-002 stayed 14h -> median of [4, 14] = 9.0 h)
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-06-09T14:00:00Z", "GIT_COMMITTER_DATE": "2026-06-09T14:00:00Z"}
    subprocess.run(["git", "-C", str(mem), "commit", "--amend", "--no-edit", "-q"], check=True, env=env)
    _, _, despues = _pedir(puerto, ruta="/flow")
    assert "Median: </span>9.0 h" in despues


def test_git_reset_invalida_cache(entorno, srv, puerto, monkeypatch):
    mem = _proyecto_con_tareas(entorno, monkeypatch)
    _commit_tarea(mem, "tasks/T-002-b.md", "merged", "2026-06-09T05:00:00Z")
    assert "2 measured tasks" in _pedir(puerto, ruta="/flow")[2]

    subprocess.run(["git", "-C", str(mem), "reset", "--hard", "-q", "HEAD~1"], check=True)
    assert "1 measured task" in _pedir(puerto, ruta="/flow")[2]


def test_lectura_fallida_no_se_guarda_en_cache(entorno, srv, puerto, monkeypatch):
    mem = _proyecto_con_tareas(entorno, monkeypatch)
    real = subprocess.run
    fallar = [True]

    def run(cmd, *a, **k):
        if fallar[0] and str(mem) in cmd and "log" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"transient error")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)

    _, _, primero = _pedir(puerto, ruta="/flow")
    assert "not read" in primero and "git log failed" in primero

    fallar[0] = False
    _, _, segundo = _pedir(puerto, ruta="/flow")
    assert "not read" not in segundo and "1 measured task" in segundo


# ───────────────────────── criterion 11: concurrent requests ─────────────────────────

def test_peticiones_simultaneas_dan_las_mismas_cifras_sin_errores(entorno, srv, puerto, monkeypatch):
    _proyecto_con_tareas(entorno, monkeypatch, "uno")
    _proyecto_con_tareas(entorno, monkeypatch, "dos")
    rutas = ["/flow?days=7", "/flow?days=30", "/flow?days=90", "/", "/tasks"] * 3

    def pedir(ruta: str) -> tuple[str, int, str]:
        st, _, body = _pedir(puerto, ruta=ruta)
        return ruta, st, body

    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(pool.map(pedir, rutas))

    assert all(st == 200 for _, st, _ in resultados)
    por_ruta: dict[str, set[str]] = {}
    for ruta, _, body in resultados:
        por_ruta.setdefault(ruta, set()).add(body)
    assert all(len(cuerpos) == 1 for cuerpos in por_ruta.values())
    assert "1 measured task" in next(iter(por_ruta["/flow?days=30"]))


# ───────────────────────── criteria 12 & 13: shared cache with / and /tasks, identical output ─────────────────────────

def test_inicio_y_tasks_usan_el_mismo_historial_guardado_con_salida_identica(entorno, srv, puerto, monkeypatch):
    _proyecto_con_tareas(entorno, monkeypatch)
    # Cold baseline of / and /tasks
    panel_historial.limpiar_cache()
    inicio_frio = _pedir(puerto, ruta="/")[2]
    panel_historial.limpiar_cache()
    tasks_frio = _pedir(puerto, ruta="/tasks")[2]

    # Populate cache via /flow, then load / and /tasks -> zero git log / git cat-file and identical HTML!
    panel_historial.limpiar_cache()
    antes = _foto(entorno["tmp"])
    assert _pedir(puerto, ruta="/flow")[0] == 200
    llamadas = _contar_git(monkeypatch)
    inicio_caliente = _pedir(puerto, ruta="/")[2]
    tasks_caliente = _pedir(puerto, ruta="/tasks")[2]
    assert _pesados(llamadas) == []
    assert inicio_caliente == inicio_frio
    assert tasks_caliente == tasks_frio

    # Reverse direction: populate via /tasks, then /flow needs zero git log / git cat-file
    panel_historial.limpiar_cache()
    assert _pedir(puerto, ruta="/tasks")[0] == 200
    llamadas.clear()
    assert _pedir(puerto, ruta="/flow")[0] == 200
    assert _pesados(llamadas) == []
    assert _foto(entorno["tmp"]) == antes
