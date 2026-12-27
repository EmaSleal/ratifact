"""`ratifact report` parity with `main` (1b861f0) on damaged memories (criteria 20 & 21): missing task blob, failing
`git log`, failing `git cat-file`, and repository without commits. Every case asserts exact fixed report lines; the
missing-blob case also verifies `/flow` and the in-memory cache still reject it as unread without caching."""
from __future__ import annotations

import datetime as dt
import os
import subprocess
from pathlib import Path

import pytest

from ratifact import flujo_historial, informe_flujo, panel_historial, registros
from test_informe_flujo import AHORA, _commit_tarea, _configurar_proyectos, _git, _init_mem
from web_comun import _agregar_proyecto, _pedir, _proyecto_git, hoy, puerto, sano  # noqa: F401

DESDE = AHORA - dt.timedelta(days=14)


@pytest.fixture(autouse=True)
def _limpiar():
    panel_historial.limpiar_cache()
    yield
    panel_historial.limpiar_cache()


def test_blob_faltante_en_report_igual_a_main_y_no_leido_en_flow(entorno, srv, puerto, monkeypatch):
    """Deleting a single task blob from `.git/objects/` still measures the healthy tasks in `ratifact report`
    (identical to main 1b861f0, failing on 9d82a0d), while `/flow` marks the project `not read` and never caches it."""
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    mem = _proyecto_git(entorno, "danada")
    # Two healthy tasks (one with rework) + one task whose initial blob will be deleted from .git/objects/
    _commit_tarea(mem, "tasks/T-001-ok.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-ok.md", "in_progress", "2026-06-01T04:00:00Z")
    _commit_tarea(mem, "tasks/T-001-ok.md", "merged", "2026-06-01T06:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "todo", "2026-06-02T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "changes_requested", "2026-06-02T02:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "merged", "2026-06-02T05:00:00Z")
    _commit_tarea(mem, "tasks/T-003-rota.md", "todo", "2026-06-03T00:00:00Z", cuerpo="unique blob to delete")
    sha_borrado = _git(mem, "rev-parse", "HEAD:tasks/T-003-rota.md").stdout.strip()
    _commit_tarea(mem, "tasks/T-003-rota.md", "in_progress", "2026-06-03T08:00:00Z", cuerpo="second version")
    objeto = mem / ".git" / "objects" / sha_borrado[:2] / sha_borrado[2:]
    os.chmod(objeto, 0o600)
    objeto.unlink()

    # Criterion 20: exact `ratifact report` output matching main (1b861f0)
    assert informe_flujo.seccion(DESDE, "danada", ahora=AHORA) == [
        "  danada: 2 measured tasks · no data: 1",
        "    todo               median 3.0 h · mean 3.0 h · 2 tasks  ← longest wait",
        "    in_progress        median 2.0 h · mean 2.0 h · 1 task",
        "    in_review          — · 0 tasks",
        "    changes_requested  median 3.0 h · mean 3.0 h · 1 task",
        "    rework: 1 of 2, 50 %",
        "    WIP: todo 0 · in_progress 1 · in_review 0 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ]

    # Criterion 21: `/flow` and the cache still reject the missing blob as unread and never cache it
    res = panel_historial.leer_historial(mem)
    assert res.historial is None and res.estado == flujo_historial.FALLO_CAT_FILE
    assert panel_historial._CACHE == {}

    bueno = _proyecto_git(entorno, "bueno")
    _commit_tarea(bueno, "tasks/T-001-ok.md", "todo", "2026-06-09T00:00:00Z")
    _commit_tarea(bueno, "tasks/T-001-ok.md", "merged", "2026-06-09T03:00:00Z")

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    assert panel_historial._clave(mem) not in panel_historial._CACHE
    assert panel_historial._clave(bueno) in panel_historial._CACHE
    bloque = cuerpo.split('<h2><a href="/p/danada">danada</a>', 1)[1].split("</section>", 1)[0]
    assert '<span class="noleido">not read</span>' in bloque
    assert f"Not read: {flujo_historial.FALLO_CAT_FILE}" in bloque
    for prohibido in ("measured", "Rework:", "WIP:", "3.0 h", "50 %"):
        assert prohibido not in bloque
    tabla = cuerpo.split('<div class="flujo-resumen">', 1)[1].split("</div>", 1)[0]
    fila_danada = next(tr for tr in tabla.splitlines() if ">danada</a>" in tr)
    assert '<span class="noleido">not read</span>' in fila_danada
    for prohibido in ("3.0 h", "50 %", ">0<", ">1<", ">2<"):
        assert prohibido not in fila_danada


def test_git_log_falla_en_report_igual_a_main(entorno, monkeypatch):
    mem = _init_mem(entorno["tmp"] / "mem-log-fail")
    _commit_tarea(mem, "tasks/T-001-ok.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-ok.md", "in_review", "2026-06-01T05:00:00Z")
    _configurar_proyectos(entorno, {"demo": mem})
    real = subprocess.run

    def fallar_log(cmd, *a, **k):
        if "log" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"fatal: bad object")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", fallar_log)

    assert informe_flujo.seccion(DESDE, "demo", ahora=AHORA) == [
        "  demo: 0 measured tasks · no data: 1",
        "    todo               — · 0 tasks",
        "    in_progress        — · 0 tasks",
        "    in_review          — · 0 tasks",
        "    changes_requested  — · 0 tasks",
        "    rework: —",
        "    WIP: todo 0 · in_progress 0 · in_review 1 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ]


def test_git_cat_file_falla_en_report_igual_a_main(entorno, monkeypatch):
    mem = _init_mem(entorno["tmp"] / "mem-cat-fail")
    # One old open task (outside 14d -> excluded from no-data, kept in WIP) + one in-period open task
    _commit_tarea(mem, "tasks/T-001-old.md", "todo", "2026-04-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-old.md", "in_progress", "2026-04-02T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002-new.md", "todo", "2026-06-05T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002-new.md", "in_review", "2026-06-06T00:00:00Z")
    _configurar_proyectos(entorno, {"demo": mem})
    real = subprocess.run

    def fallar_cat(cmd, *a, **k):
        if "cat-file" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"fatal: cat-file")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", fallar_cat)

    assert informe_flujo.seccion(DESDE, "demo", ahora=AHORA) == [
        "  demo: 0 measured tasks · no data: 1",
        "    todo               — · 0 tasks",
        "    in_progress        — · 0 tasks",
        "    in_review          — · 0 tasks",
        "    changes_requested  — · 0 tasks",
        "    rework: —",
        "    WIP: todo 0 · in_progress 1 · in_review 1 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ]


def test_repo_sin_commits_en_report_igual_a_main(entorno):
    con_tareas = _init_mem(entorno["tmp"] / "mem-sin-commits-tareas")
    (con_tareas / "tasks").mkdir()
    (con_tareas / "tasks" / "T-001-x.md").write_text("---\nid: T-001\nstatus: todo\n---\n", encoding="utf-8")
    (con_tareas / "tasks" / "T-002-y.md").write_text("---\nid: T-002\nstatus: merged\n---\n", encoding="utf-8")
    _configurar_proyectos(entorno, {"demo": con_tareas})

    assert informe_flujo.seccion(DESDE, "demo", ahora=AHORA) == [
        "  demo: 0 measured tasks · no data: 2",
        "    todo               — · 0 tasks",
        "    in_progress        — · 0 tasks",
        "    in_review          — · 0 tasks",
        "    changes_requested  — · 0 tasks",
        "    rework: —",
        "    WIP: todo 1 · in_progress 0 · in_review 0 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ]

    sin_tareas = _init_mem(entorno["tmp"] / "mem-sin-commits-vacio")
    _configurar_proyectos(entorno, {"vacio": sin_tareas})
    assert informe_flujo.seccion(DESDE, "vacio", ahora=AHORA) == ["  no tasks in the period"]
