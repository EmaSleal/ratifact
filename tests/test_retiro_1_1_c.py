"""Pruebas de T-044 (retiro 1.1 parte C): modos de update_document, marcador (parcial) y opciones de medir_estructura."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from conftest import log_git
from test_analizar_uso import _correr, _log_filas, _log_filas

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "medir_estructura.py"


# ───────────────────────── criterio 4: modos de update_document ─────────────────────────

@pytest.mark.parametrize("modo", ["anexar", "reemplazar"])
def test_modos_en_espanol_ya_no_se_aceptan(srv, proyecto, modo):
    srv.create_document(project="demo", path="docs/n.md", content="uno")
    commits = log_git(proyecto["repo"])
    salida = srv.update_document(project="demo", path="docs/n.md", content="dos", mode=modo)
    assert salida.startswith("ERROR: Invalid mode") and "replace, append" in salida, salida
    assert (proyecto["repo"] / "docs" / "n.md").read_text() == "uno\n" and log_git(proyecto["repo"]) == commits


@pytest.mark.parametrize("modo,esperado", [("replace", "dos\n"), ("append", "uno\n\ndos\n")])
def test_modos_en_ingles_funcionan(srv, proyecto, modo, esperado):
    srv.create_document(project="demo", path="docs/n.md", content="uno")
    assert f"saved ({modo})" in srv.update_document(project="demo", path="docs/n.md", content="dos", mode=modo)
    assert (proyecto["repo"] / "docs" / "n.md").read_text() == esperado


# ───────────────────────── criterio 5: (parcial) en resolves ─────────────────────────

def test_resolves_con_parcial_se_rechaza_y_pide_partial(srv, proyecto):
    srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Resolver")
    commits = log_git(proyecto["mem"])
    salida = srv.create_task(project="demo", title="T", goal="o", acceptance_criteria="c",
                             resolves="P-001 (parcial)")
    assert salida.startswith("ERROR:") and "(partial)" in salida, salida
    assert not list((proyecto["mem"] / "tasks").glob("T-*.md")) and log_git(proyecto["mem"]) == commits


def test_resolves_con_partial_funciona(srv, proyecto):
    srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Resolver")
    salida = srv.create_task(project="demo", title="T", goal="o", acceptance_criteria="c",
                             resolves="P-001 (partial)")
    assert salida.startswith("T-001 created"), salida
    assert "- P-001 (partial) · Parry" in next((proyecto["mem"] / "tasks").glob("T-001-*.md")).read_text()


def test_informe_de_memoria_sigue_leyendo_parcial_en_tareas_viejas(srv, proyecto, entorno, monkeypatch, capsys):
    """Dato histórico: una tarea ya integrada con `resolves: P-001 (parcial)` se sigue reportando."""
    srv.add_pending(project="demo", topic="Uno", context="c", kind="actionable", next="Resolver")
    tareas = proyecto["mem"] / "tasks"
    tareas.mkdir(parents=True, exist_ok=True)
    (tareas / "T-001-vieja.md").write_text(
        "---\nid: T-001\ntitle: Vieja\nstatus: merged\ndate: 2026-10-01\nresolves: P-001 (parcial)\n---\n"
        "# T-001 — Vieja\n\n## Goal\n\ng\n", encoding="utf-8")
    log = _log_filas(entorno["tmp"] / "log" / "uso.jsonl", [{"herramienta": "search", "resp_chars": 10}])
    _correr(monkeypatch, "--log", str(log))
    seccion = capsys.readouterr().out.split("Open pending items referenced by merged tasks\n")[1]
    assert seccion.split("\n\n")[0].splitlines()[:3] == [
        "  demo", "    declared in resolves:", "      P-001: T-001 (merged 2026-10-01)"]


# ───────────────────────── criterio 7: opciones de medir_estructura ─────────────────────────

@pytest.mark.parametrize("argv", [["lecturas", "--days", "7", "--dias", "7"], ["lecturas", "--days", "7", "--proyecto", "x"],
                                  ["repos", "r", "--dias", "7"]])
def test_medir_estructura_sin_opciones_en_espanol(argv):
    p = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True)
    assert p.returncode == 2 and "unrecognized arguments" in p.stderr, p.stderr


def test_medir_estructura_acepta_days_y_project(tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT), "lecturas", "--days", "1", "--base", str(tmp_path),
                        "--project", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
