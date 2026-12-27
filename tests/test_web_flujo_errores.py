"""`ratifact web` /flow error handling (criterion 7): every unreadable-history case shows its reason and never
time/rework/WIP zeros, while every healthy project still renders and the page returns 200."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from ratifact import flujo_historial, panel_historial, registros
from test_informe_flujo import AHORA, _commit_tarea
from web_comun import (_agregar_proyecto, _memoria_v2, _pedir, _proyecto_git, _registro,  # noqa: F401
                       con_problemas, hoy, puerto, sano)


@pytest.fixture(autouse=True)
def _limpiar():
    panel_historial.limpiar_cache()
    yield
    panel_historial.limpiar_cache()


def _sano_con_flujo(entorno, monkeypatch, nombre: str = "bueno") -> Path:
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    mem = _proyecto_git(entorno, nombre)
    _commit_tarea(mem, "tasks/T-001-ok.md", "todo", "2026-06-09T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-ok.md", "merged", "2026-06-09T03:00:00Z")
    return mem


def _bloque(cuerpo: str, proyecto: str) -> str:
    m = re.search(
        rf'<section class="flujo-proyecto" id="[^"]+">\n<h2><a href="/p/[^"]*">{re.escape(proyecto)}</a>.*?</section>',
        cuerpo, re.S)
    assert m, f"missing block for {proyecto}"
    return m.group(0)


def _assert_fallo_sin_cifras(cuerpo: str, proyecto: str, motivo_parcial: str) -> None:
    b = _bloque(cuerpo, proyecto)
    assert '<span class="noleido">not read</span>' in b
    assert motivo_parcial in b
    for prohibido in ("<table>", "Median", "Mean", "Rework:", "WIP:", "INDEX.md:", "0 %", "0.0 h", "0 measured"):
        assert prohibido not in b, (proyecto, prohibido, b)


def _assert_bueno_ok(cuerpo: str, nombre: str = "bueno") -> None:
    b = _bloque(cuerpo, nombre)
    assert "not read" not in b
    assert "1 measured task" in b and "3.0 h" in b and "0 of 1, 0 %" in b


# ───────────────────────── case 1: unreadable memory ─────────────────────────

def test_caso_1_memoria_ilegible(con_problemas, entorno, puerto, monkeypatch):
    _sano_con_flujo(entorno, monkeypatch)
    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "falta", "memory folder not found")
    _assert_fallo_sin_cifras(cuerpo, "danado", "schema file is damaged")
    _assert_fallo_sin_cifras(cuerpo, "viejo", "pending migration")
    _assert_fallo_sin_cifras(cuerpo, "ilegible", "not valid UTF-8")


# ───────────────────────── case 2: memory without git repository ─────────────────────────

def test_caso_2_memoria_sin_repositorio_git(entorno, srv, puerto, monkeypatch):
    _sano_con_flujo(entorno, monkeypatch)
    sin_git = _memoria_v2(entorno["base"] / ".ratifact" / "sin_git")
    _registro(sin_git, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})
    _agregar_proyecto(entorno, "sin_git", entorno["base"] / "no-existe", sin_git)
    sin_git_vacia = _memoria_v2(entorno["base"] / ".ratifact" / "sin_git_vacia")
    _agregar_proyecto(entorno, "sin_git_vacia", entorno["base"] / "no-existe", sin_git_vacia)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "sin_git", flujo_historial.SIN_GIT)
    _assert_fallo_sin_cifras(cuerpo, "sin_git_vacia", flujo_historial.SIN_GIT)


# ───────────────────────── case 3: git log fails (and damaged repo with 0 tasks) ─────────────────────────

def test_caso_3_git_log_falla_y_repo_danado_sin_tareas(entorno, srv, puerto, monkeypatch):
    _sano_con_flujo(entorno, monkeypatch)
    malo = _proyecto_git(entorno, "log_falla")
    _commit_tarea(malo, "tasks/T-001-x.md", "todo", "2026-06-09T00:00:00Z")
    danado = _proyecto_git(entorno, "danado_vacio", "2026-06-09T00:00:00Z")
    (danado / ".git" / "HEAD").write_text("basura\n", encoding="utf-8")

    real = subprocess.run

    def run(cmd, *a, **k):
        if str(malo) in cmd and "log" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"fatal: bad object")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "log_falla", flujo_historial.FALLO_LOG)
    _assert_fallo_sin_cifras(cuerpo, "danado_vacio", flujo_historial.FALLO_GIT)


# ───────────────────────── case 4: git cat-file fails & missing blob ─────────────────────────

@pytest.mark.parametrize("modo", ["exit", "missing_blob"])
def test_caso_4_git_cat_file_falla_o_falta_blob(entorno, srv, puerto, monkeypatch, modo):
    _sano_con_flujo(entorno, monkeypatch)
    malo = _proyecto_git(entorno, "cat_falla")
    _commit_tarea(malo, "tasks/T-001-x.md", "todo", "2026-06-09T00:00:00Z")
    _commit_tarea(malo, "tasks/T-001-x.md", "merged", "2026-06-09T02:00:00Z")
    real = subprocess.run

    def run(cmd, *a, **k):
        if str(malo) in cmd and "cat-file" in cmd:
            if modo == "exit":
                return subprocess.CompletedProcess(cmd, 128, b"", b"fatal")
            shas = k["input"].decode("ascii").splitlines()
            return subprocess.CompletedProcess(cmd, 0, f"{shas[0]} missing\n".encode("ascii"), b"")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "cat_falla", flujo_historial.FALLO_CAT_FILE)


# ───────────────────────── case 5: missing git binary ─────────────────────────

def test_caso_5_programa_git_ausente(entorno, srv, puerto, monkeypatch):
    _sano_con_flujo(entorno, monkeypatch)
    real = subprocess.run

    def run(cmd, *a, **k):
        if cmd and cmd[0] == "git":
            raise FileNotFoundError("git")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_fallo_sin_cifras(cuerpo, "bueno", flujo_historial.SIN_PROGRAMA_GIT)


# ───────────────────────── case 6: unparseable git output ─────────────────────────

@pytest.mark.parametrize("fase,salida", [
    ("rev-parse", b"not-a-sha\n"),
    ("log", b"garbage output\n"),
    ("log", b"COMMIT\t" + b"a" * 40 + b"\tnot-a-date\x00"),
    ("cat-file", b"broken header without size\n"),
    ("cat-file", b"a" * 40 + b" blob 999\ntruncated\n"),
])
def test_caso_6_salida_git_ininterpretable(entorno, srv, puerto, monkeypatch, fase, salida):
    _sano_con_flujo(entorno, monkeypatch)
    malo = _proyecto_git(entorno, "roto_out")
    _commit_tarea(malo, "tasks/T-001-x.md", "todo", "2026-06-09T00:00:00Z")
    _commit_tarea(malo, "tasks/T-001-x.md", "merged", "2026-06-09T02:00:00Z")
    real = subprocess.run

    def run(cmd, *a, **k):
        if str(malo) in cmd and fase in cmd:
            return subprocess.CompletedProcess(cmd, 0, salida, b"")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "roto_out", flujo_historial.SALIDA_INVALIDA)


# ───────────────────────── case 7: repository with no commits ─────────────────────────

def test_caso_7_repositorio_sin_commits(entorno, srv, puerto, monkeypatch):
    _sano_con_flujo(entorno, monkeypatch)
    _proyecto_git(entorno, "vacio_git")
    con_archivo = _proyecto_git(entorno, "sin_commits_tarea")
    _registro(con_archivo, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    _assert_bueno_ok(cuerpo)
    _assert_fallo_sin_cifras(cuerpo, "vacio_git", flujo_historial.SIN_COMMITS)
    _assert_fallo_sin_cifras(cuerpo, "sin_commits_tarea", flujo_historial.SIN_COMMITS)


# ───────────────────────── leer_flujo robustness (inherited bugs) ─────────────────────────

def test_leer_flujo_no_lanza_con_git_ausente_salida_mala_o_blob_faltante(entorno, monkeypatch):
    mem = _proyecto_git(entorno, "directo")
    _commit_tarea(mem, "tasks/T-001-x.md", "todo", "2026-06-09T00:00:00Z")
    real = subprocess.run

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("git")))
    assert flujo_historial.leer_flujo(mem).estado == flujo_historial.FALLO_GIT

    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **k:
                        subprocess.CompletedProcess(cmd, 0, b"basura\n", b"") if "log" in cmd else real(cmd, *a, **k))
    assert flujo_historial.leer_flujo(mem).estado == flujo_historial.FALLO_GIT

    def falta_blob(cmd, *a, **k):
        if "cat-file" in cmd:
            shas = k["input"].decode("ascii").splitlines()
            return subprocess.CompletedProcess(cmd, 0, f"{shas[0]} missing\n".encode("ascii"), b"")
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", falta_blob)
    # `ratifact report` tolerates a missing blob (skipping only that blob), while `/flow` marks it unread.
    assert flujo_historial.leer_flujo(mem).estado == flujo_historial.LEIDO
    res = panel_historial.leer_historial(mem)
    assert res.historial is None and res.estado == flujo_historial.FALLO_CAT_FILE
