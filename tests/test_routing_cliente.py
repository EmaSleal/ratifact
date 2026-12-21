"""T-047 (ADR-067): routing veraz por cliente (`models=client-default` fuera de la tabla de clientes),
`skipped: backup-verify` en `Workers:`, y grupo `models not applied` en `ratifact report`."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from pathlib import Path

import pytest

from conftest import RAIZ_REPO
from test_delegacion import _en_curso, _meta, _settings, _tarea
from test_informe_delegacion import _salida_report
from test_informe_tokens import _a, _activar, _en, _escribir, _l, _rama, _seccion, claude  # noqa: F401
from test_workers_adr041 import cliente

HOY = dt.date.today().isoformat()
DESDE = lambda: dt.datetime.now() - dt.timedelta(days=7)     # noqa: E731


def _forzar_routing(mem: Path, id_: str, routing: str) -> Path:
    from ratifact.registros import _escribir_registro, _leer_registro
    archivo = _tarea(mem, id_)
    meta, cuerpo = _leer_registro(archivo)
    meta["routing"] = routing
    _escribir_registro(archivo, meta, cuerpo)
    subprocess.run(["git", "-C", str(mem), "add", str(archivo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(mem), "commit", "-m", f"fixture {id_}"], check=True, capture_output=True)
    return archivo


# ───────────────────────── criterio 1: routing por cliente ─────────────────────────

def test_routing_claude_code_conserva_modelos_y_otros_graban_client_default(srv, proyecto, entorno):
    from ratifact import build
    _settings(entorno, {"models": {"explore": "haiku", "write": "sonnet", "verify": "sonnet"}})
    bid = re.escape(build.build_id())
    at_re = r"\d{4}-\d\d-\d\dT\d\d:\d\d[+-]\d\d:\d\d"

    with cliente("claude-code", "2.1.340"):
        _en_curso(srv, "T-001")
    r_cc = _meta(proyecto["mem"], "T-001")["routing"]
    assert re.fullmatch(
        rf"explore=haiku,write=sonnet,verify=sonnet · delegation=required · build={bid} · at={at_re} · client=claude-code/2\.1\.340",
        r_cc,
    ), r_cc

    for id_, nombre, version, esperado in (
        ("T-002", "codex-mcp-client", "0.169.0", r"codex-mcp-client/0\.169\.0"),
        ("T-003", "antigravity-client", "v1.0.0", r"antigravity-client/v1\.0\.0"),
        ("T-004", None, None, r"unknown"),
    ):
        with cliente(nombre, version, info=(nombre is not None)):
            _en_curso(srv, id_)
        r = _meta(proyecto["mem"], id_)["routing"]
        assert re.fullmatch(
            rf"models=client-default · delegation=required · build={bid} · at={at_re} · client={esperado}",
            r,
        ), (id_, r)


# ───────────────────────── criterio 2: skipped: backup-verify ─────────────────────────

def test_skipped_backup_verify_en_client_default_y_en_claude_code(srv, proyecto):
    from ratifact.workers import parsear_workers

    # Parser acepta skipped: backup-verify con nota (solo o junto a skipped: explore) y rechaza sin nota.
    ok = parsear_workers("Workers: explore/codex×1, write/codex×1, verify/codex×1, skipped: backup-verify — note: single-model client")
    assert ok.omitidos == ["backup-verify"] and ok.nota == "single-model client"
    ambos = parsear_workers("Workers: write/codex×1, verify/codex×1, skipped: explore, skipped: backup-verify — note: explored; single model")
    assert ambos.omitidos == ["explore", "backup-verify"]
    with pytest.raises(ValueError, match="note"):
        parsear_workers("Workers: explore/codex×1, write/codex×1, verify/codex×1, skipped: backup-verify")

    # Con cliente fuera de la tabla (models=client-default): con nota no avisa; sin nota avisa nota obligatoria.
    with cliente("codex-mcp-client", "0.169.0"):
        _en_curso(srv, "T-001")
    sin_aviso = srv.update_task(
        project="demo", id="T-001", status="in_review", commit="main",
        result="Hecho.\nWorkers: explore/codex×1, write/codex×1, verify/codex×1, skipped: backup-verify — note: client uses a single model\nStructure: none",
    )
    assert "T-001 → in_review" in sin_aviso and "⚠" not in sin_aviso, sin_aviso

    with cliente("codex-mcp-client", "0.169.0"):
        _en_curso(srv, "T-002")
    sin_nota = srv.update_task(
        project="demo", id="T-002", status="in_review",
        result="Hecho.\nWorkers: explore/codex×1, write/codex×1, verify/codex×1, skipped: backup-verify\nStructure: none",
    )
    assert "⚠" in sin_nota and "note" in sin_nota and "skipped: backup-verify" in sin_nota, sin_nota

    # Sin explore ni skipped: explore, aunque declare skipped: backup-verify, sigue avisando por explore.
    with cliente("codex-mcp-client", "0.169.0"):
        _en_curso(srv, "T-003")
    sin_explore = srv.update_task(
        project="demo", id="T-003", status="in_review",
        result="Hecho.\nWorkers: write/codex×1, verify/codex×1, skipped: backup-verify — note: single model\nStructure: none",
    )
    assert "⚠" in sin_explore and "no explore worker" in sin_explore, sin_explore

    # Con cliente de la tabla (claude-code): skipped: backup-verify avisa que sí puede verificar en otro modelo.
    with cliente("claude-code", "2.1.340"):
        _en_curso(srv, "T-004")
    en_cc = srv.update_task(
        project="demo", id="T-004", status="in_review",
        result="Hecho.\nWorkers: explore/haiku×1, write/sonnet×1, verify/sonnet×1, skipped: backup-verify — note: rate limit\nStructure: none",
    )
    assert "T-004 → in_review" in en_cc and "⚠" in en_cc
    assert "backup-verify" in en_cc and "another model" in en_cc, en_cc


# ───────────────────────── criterio 3: report agrupa "models not applied" ─────────────────────────

def _memoria_mixta(srv, proyecto, monkeypatch):
    mem = proyecto["mem"]
    # T-001: Claude Code (en la tabla)
    srv.create_task(project="demo", title="CC", goal="o", acceptance_criteria="c")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(10).isoformat())
    with cliente("claude-code", "2.1.340"):
        srv.update_task(project="demo", id="T-001", status="in_progress")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(20).isoformat())
    srv.update_task(project="demo", id="T-001", status="in_review",
                    result="Workers: explore/haiku×1, write/sonnet×1, verify/sonnet×1, rework: write×1 — note: fix\nStructure: none")
    _forzar_routing(
        mem, "T-001",
        f"explore=haiku,write=sonnet,verify=sonnet · delegation=required · build=1.0.0+aaaaaaa · at={HOY}T09:00-06:00 · client=claude-code/2.1.340",
    )

    # T-002: Codex (nuevo formato models=client-default)
    srv.create_task(project="demo", title="Codex", goal="o", acceptance_criteria="c")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(30).isoformat())
    with cliente("codex-mcp-client", "0.169.0"):
        srv.update_task(project="demo", id="T-002", status="in_progress")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(40).isoformat())
    srv.update_task(project="demo", id="T-002", status="in_review",
                    result="Workers: explore/codex×1, write/codex×1, verify/codex×1, skipped: backup-verify — note: single model\nStructure: none")
    _forzar_routing(
        mem, "T-002",
        f"models=client-default · delegation=required · build=1.0.0+bbbbbbb · at={HOY}T10:00-06:00 · client=codex-mcp-client/0.169.0",
    )

    # T-003: Antigravity antigua (modelos declarados pero client= fuera de la tabla)
    srv.create_task(project="demo", title="Antigravity", goal="o", acceptance_criteria="c")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(50).isoformat())
    with cliente("antigravity-client", "v1.0.0"):
        srv.update_task(project="demo", id="T-003", status="in_progress")
    monkeypatch.setenv("GIT_COMMITTER_DATE", _en(60).isoformat())
    srv.update_task(project="demo", id="T-003", status="in_review",
                    result="Workers: explore/gemini×1, write/gemini×1, verify/gemini×1\nStructure: none")
    _forzar_routing(
        mem, "T-003",
        f"explore=haiku,write=sonnet,verify=sonnet · delegation=required · build=1.0.0+ccccccc · at={HOY}T11:00-06:00 · client=antigravity-client/v1.0.0",
    )


def test_report_agrupa_models_not_applied_en_delegacion_y_tokens(srv, proyecto, entorno, claude, monkeypatch, capsys):
    from ratifact.informe_delegacion import indicador_delegacion
    _memoria_mixta(srv, proyecto, monkeypatch)

    # Sección Delegation: T-002 y T-003 salen de per build y aparecen en "models not applied".
    lineas = indicador_delegacion(DESDE(), "demo")
    por_build = [l for l in lineas if l.startswith(("    per build ", "    without build"))]
    assert por_build == [
        "    per build 1.0.0+aaaaaaa: 1 task · 1 delegated · rework 100 %",
    ], lineas
    assert "    models not applied: 2 tasks · 2 delegated · rework 0 %" in lineas, lineas
    assert not any("1.0.0+bbbbbbb" in l or "1.0.0+ccccccc" in l for l in lineas), lineas

    # Sección Token usage: solo T-001 cuenta en cifras por modelo; T-002 y T-003 se excluyen y se agrupan aparte.
    cwd = proyecto["repo"]
    for n, (id_, minu, sal) in enumerate((("T-001", 15, 10), ("T-002", 35, 900), ("T-003", 55, 800))):
        r = _rama(proyecto, id_)
        _escribir(claude / f"s{n}.jsonl", [_a(minu - 5, cwd, r), _l(minu, cwd, r, mid=f"m{n}", sal=sal, cr=100)])
    _activar(entorno)
    s = _seccion(entorno, capsys)
    assert "    T-001 · delegation=required\n" in s, s
    assert "T-002" not in s and "T-003" not in s, s
    assert "    delegated: 1 of 1 task with data · average per task — main session: out 10 · cache read 100; " \
           "workers: out 0 · cache read 0\n" in s, s
    assert "    models not applied: 2 tasks (excluded from per-model token usage)\n" in s, s


# ───────────────────────── criterio 4: ninguna tarea existente se reescribe ─────────────────────────

def test_report_no_reescribe_tareas_existentes_ni_crea_commits(srv, proyecto, entorno, claude, monkeypatch, capsys):
    _memoria_mixta(srv, proyecto, monkeypatch)
    mem = proyecto["mem"]
    archivos = sorted((mem / "tasks").glob("T-*.md"))
    antes_contenido = {p.name: p.read_bytes() for p in archivos}
    antes_head = subprocess.run(["git", "-C", str(mem), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    antes_count = subprocess.run(["git", "-C", str(mem), "rev-list", "--count", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    _activar(entorno)
    _salida_report(entorno, capsys, [{"herramienta": "get_context", "resp_chars": 10, "error": False,
                                      "ts": dt.datetime.now().isoformat(timespec="seconds"), "proyecto": "demo"}])

    despues_head = subprocess.run(["git", "-C", str(mem), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    despues_count = subprocess.run(["git", "-C", str(mem), "rev-list", "--count", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    estado = subprocess.run(["git", "-C", str(mem), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip()
    assert despues_head == antes_head and despues_count == antes_count and estado == ""
    assert {p.name: p.read_bytes() for p in sorted((mem / "tasks").glob("T-*.md"))} == antes_contenido


# ───────────────────────── criterio 5: tabla única en código ─────────────────────────

def test_tabla_unica_de_clientes_usada_por_update_task_y_report(srv, proyecto, monkeypatch):
    from ratifact import delegacion
    from ratifact.informe_delegacion import indicador_delegacion

    assert delegacion.CLIENTES_MODELOS == frozenset({"claude-code"})
    # Sin duplicación de "claude-code" en los módulos de informe
    for rel in ("ratifact/informe_delegacion.py", "ratifact/informe_tokens.py", "ratifact/workers.py"):
        assert "claude-code" not in (RAIZ_REPO / rel).read_text(encoding="utf-8"), rel

    # Cambiar la tabla única afecta a la vez a update_task(in_progress) y a report.
    monkeypatch.setattr(delegacion, "CLIENTES_MODELOS", frozenset({"claude-code", "otro-cliente"}))
    with cliente("otro-cliente", "1.0"):
        _en_curso(srv, "T-001")
    routing = _meta(proyecto["mem"], "T-001")["routing"]
    assert routing.startswith("explore=session,write=session,verify=session · delegation=required · "), routing
    lineas = indicador_delegacion(DESDE(), "demo")
    assert not any("models not applied" in l for l in lineas), lineas


# ───────────────────────── criterio 7: documentación y skill ─────────────────────────

@pytest.mark.parametrize("rel", [
    "README.md",
    "LEEME.md",
    "docs/optional-integrations.md",
    "ratifact/skills/run-task/SKILL.md",
])
def test_docs_y_skill_documentan_client_default_y_backup_verify(rel):
    texto = (RAIZ_REPO / rel).read_text(encoding="utf-8")
    assert "models=client-default" in texto, rel
    assert "skipped: backup-verify" in texto, rel
    assert re.search(
        r"per-client model configuration does not exist yet|configuración de modelos por cliente (?:aún no existe|no existe aún)",
        texto,
        re.I,
    ), rel
