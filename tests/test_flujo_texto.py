"""Exact text of the task flow section and of the whole `ratifact report`, so that splitting read, figures and format
(ADR-064) cannot change a byte."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import types
from pathlib import Path

from test_informe_flujo import AHORA, _commit_tarea, _configurar_proyectos, _init_mem

from ratifact import informe_flujo

DESDE = AHORA - dt.timedelta(days=14)


def _suelta(mem: Path, nombre: str, estado: str, fecha: str) -> None:
    """A task file that git never saw."""
    (mem / "tasks").mkdir(parents=True, exist_ok=True)
    (mem / f"tasks/{nombre}.md").write_text(f"---\nstatus: {estado}\ndate: {fecha}\n---\n", encoding="utf-8")


def _memoria_mixta(mem: Path) -> Path:
    """One measured task, one finished before the period, and two files git never saw (one dated in the period)."""
    _init_mem(mem)
    _commit_tarea(mem, "tasks/T-001.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001.md", "merged", "2026-06-01T03:00:00Z")
    _commit_tarea(mem, "tasks/T-002.md", "todo", "2026-05-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002.md", "merged", "2026-05-02T00:00:00Z")
    _suelta(mem, "T-003", "in_review", "2026-06-05")
    _suelta(mem, "T-004", "todo", "2026-01-01")
    return mem


def _sin_datos(nombre: str, n: int, wip: str) -> list[str]:
    return [f"  {nombre}: 0 measured tasks · no data: {n}",
            "    todo               — · 0 tasks",
            "    in_progress        — · 0 tasks",
            "    in_review          — · 0 tasks",
            "    changes_requested  — · 0 tasks",
            "    rework: —",
            f"    WIP: {wip}"]


WIP_MIXTA = "todo 1 · in_progress 0 · in_review 1 · changes_requested 0"


def _fallar(monkeypatch, subcomando: str) -> None:
    """Make that git subcommand exit nonzero."""
    original = subprocess.run

    def run(cmd, *a, **k):
        if subcomando in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"fatal")
        return original(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)


def _seccion(entorno, proyectos: dict[str, Path]) -> list[str]:
    _configurar_proyectos(entorno, proyectos)
    return informe_flujo.seccion(DESDE, None, ahora=AHORA)


def test_texto_memoria_sin_git(entorno):
    mem = entorno["tmp"] / "mem"
    _suelta(mem, "T-001", "todo", "2026-06-05")
    _suelta(mem, "T-002", "merged", "2026-01-01")      # counted whatever its date
    assert _seccion(entorno, {"m": mem}) == [
        *_sin_datos("m", 2, "todo 1 · in_progress 0 · in_review 0 · changes_requested 0"),
        f"  {informe_flujo.NOTA}"]


def test_texto_git_log_falla(entorno, monkeypatch):
    mem = _memoria_mixta(entorno["tmp"] / "mem")
    _fallar(monkeypatch, "log")
    assert _seccion(entorno, {"m": mem}) == [*_sin_datos("m", 4, WIP_MIXTA), f"  {informe_flujo.NOTA}"]


def test_texto_git_cat_file_falla(entorno, monkeypatch):
    """Only tasks with a revision (or, never committed, a date) in the period count as no data."""
    mem = _memoria_mixta(entorno["tmp"] / "mem")
    _fallar(monkeypatch, "cat-file")
    assert _seccion(entorno, {"m": mem}) == [*_sin_datos("m", 2, WIP_MIXTA), f"  {informe_flujo.NOTA}"]


def test_texto_sin_tareas_en_el_periodo(entorno):
    mem = _init_mem(entorno["tmp"] / "mem")
    _commit_tarea(mem, "tasks/T-001.md", "todo", "2026-05-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001.md", "merged", "2026-05-02T00:00:00Z")
    assert _seccion(entorno, {"m": mem}) == ["  no tasks in the period"]


def test_texto_proyecto_omitido(entorno):
    """A project without task files and one with nothing in the period leave no line."""
    vacia = _init_mem(entorno["tmp"] / "vacia")
    vieja = _init_mem(entorno["tmp"] / "vieja")
    _commit_tarea(vieja, "tasks/T-001.md", "todo", "2026-05-01T00:00:00Z")
    _commit_tarea(vieja, "tasks/T-001.md", "merged", "2026-05-02T00:00:00Z")
    nogit = entorno["tmp"] / "nogit"
    _suelta(nogit, "T-001", "merged", "2026-06-05")
    assert _seccion(entorno, {"vacia": vacia, "vieja": vieja, "nogit": nogit}) == [
        *_sin_datos("nogit", 1, "todo 0 · in_progress 0 · in_review 0 · changes_requested 0"),
        f"  {informe_flujo.NOTA}"]


def _empate(mem: Path, estados: list[str]) -> Path:
    """One task that stays 3 h in each of `estados`."""
    _init_mem(mem)
    for hora, estado in enumerate([*estados, "merged"]):
        _commit_tarea(mem, "tasks/T-001.md", estado, f"2026-06-01T{hora * 3:02d}:00:00Z")
    return mem


def test_texto_empate_de_espera_gana_el_primero_de_la_cola(entorno):
    a = _empate(entorno["tmp"] / "a", ["in_review", "todo"])
    b = _empate(entorno["tmp"] / "b", ["changes_requested", "in_review"])
    lineas = _seccion(entorno, {"a": a, "b": b})
    assert [l for l in lineas[:-1] if "longest wait" in l] == [
        "    todo               median 3.0 h · mean 3.0 h · 1 task  ← longest wait",
        "    in_review          median 3.0 h · mean 3.0 h · 1 task  ← longest wait"]


class _Reloj(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return AHORA.astimezone(tz) if tz else AHORA.replace(tzinfo=None)


def test_texto_completo_de_report(entorno, monkeypatch, capsys):
    from ratifact import cli, informe
    monkeypatch.setattr(informe, "dt", types.SimpleNamespace(datetime=_Reloj, timedelta=dt.timedelta))
    monkeypatch.setattr(informe_flujo, "_ahora", lambda: AHORA)
    _configurar_proyectos(entorno, {"demo": _memoria_mixta(entorno["tmp"] / "mem")})
    log = entorno["tmp"] / "uso.jsonl"
    log.write_text(json.dumps({"ts": "2026-06-10T11:00:00", "herramienta": "get_context", "proyecto": "demo",
                               "resp_chars": 40, "ms": 1.0, "error": False}) + "\n", encoding="utf-8")
    cli.main(["report", "--log", str(log), "--days", "14"])
    assert capsys.readouterr().out == INFORME


INFORME = """\
Period: last 14 days · 1 call

tool                      calls   errors   resp. tokens (avg)  ms (p95)
get_context                   1        0                   10         1

Response size per tool (characters)
tool                        p50      p90      max
get_context                  40       40       40

Largest responses
  2026-06-10T11:00:00 get_context [demo] 40 characters

Indicators
- Startup cost per chat: ~10 tokens (target < 2000). Chats started: 1
- get_context size per project (reference 2,000 tokens = 8,000 characters; warning if the p50 exceeds it):
  demo: p50 40 characters (~10 tokens) · max 40 (~10 tokens) · 1 call
- Session closes: 0 · INDEX regenerations: 0 (the close prompt is never used: INDEX goes stale)
- Decisions created in the period (per the memory): demo: accepted 0 · proposed 0 · superseded 0 · rejected 0
- Open proposals today: 0 · older than 7 days: 0
- Internal server failures: 0 (0.00 %) · validation rejections: 0 (expected use, e.g. accepting without a quote or an invalid name)
- Real-use criterion for 1.0 (≥300 calls, <1 % internal failures, 14 elapsed days of telemetry): 1 call · 0 elapsed days since the first record · 1 day with use → not yet

Delegation: tasks with `routing:` changed in the period
  demo: 0 tasks with routing · required 0 · with workers 0 · compliance — · escalations 0 · without routing (before the policy): 1
    delegated: 0 tasks · reviews (changes_requested) average — · in_progress → in_review average — h
    not delegated: 0 tasks · reviews (changes_requested) average — · in_progress → in_review average — h
    rework — · resends 0 · escalations 0
    explore skipped 0 of 0 delegated

Task flow (time per status)
  demo: 1 measured task · no data: 1
    todo               median 3.0 h · mean 3.0 h · 1 task  ← longest wait
    in_progress        — · 0 tasks
    in_review          — · 0 tasks
    changes_requested  — · 0 tasks
    rework: 0 of 1, 0 %
    WIP: todo 1 · in_progress 0 · in_review 1 · changes_requested 0
  Note: "longest wait" compares only queue statuses (todo, in_review, changes_requested); in_progress is execution, not wait. It is informative, not a verdict — the longest queue usually forms in front of the constraint.

Open pending items referenced by merged tasks
  demo
    declared in resolves: (none)
    mentioned in the spec: (none)
    mentioned in the Result: (none)
"""
