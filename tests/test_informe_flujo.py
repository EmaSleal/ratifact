"""`ratifact report` task flow section (Theory of Constraints, ADR-064): time per status, rework and WIP computed
read-only from each memory's git history."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest

from test_analizar_uso import _log_filas
from test_textos_sin_adr import sin_citas, sin_espanol

UTC = dt.timezone.utc
AHORA = dt.datetime(2026, 6, 10, 12, 0, 0, tzinfo=UTC)


def _git(repo: Path, *args: str, fecha: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ}
    if fecha:
        env["GIT_AUTHOR_DATE"] = fecha
        env["GIT_COMMITTER_DATE"] = fecha
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env)


def _init_mem(ruta: Path) -> Path:
    ruta.mkdir(parents=True, exist_ok=True)
    _git(ruta, "init", "-q", "-b", "main")
    return ruta


def _commit_tarea(mem: Path, rel: str, estado: str, fecha: str, *, clave_estado: str = "status",
                  titulo: str = "Task", mensaje: str = "unrelated commit message", cuerpo: str = "body") -> None:
    ruta = mem / rel
    ruta.parent.mkdir(parents=True, exist_ok=True)
    id_ = ruta.stem.split("-")[0] + "-" + ruta.stem.split("-")[1]
    clave_titulo = "titulo" if clave_estado == "estado" else "title"
    ruta.write_text(f"---\nid: {id_}\n{clave_titulo}: {titulo}\n{clave_estado}: {estado}\n---\n{cuerpo}\n",
                    encoding="utf-8")
    _git(mem, "add", "--", rel)
    _git(mem, "commit", "-q", "-m", mensaje, fecha=fecha)


def _configurar_proyectos(entorno: dict, proyectos: dict[str, Path]) -> None:
    datos = {nombre: {"path": str(entorno["base"] / nombre), "memory": str(mem)} for nombre, mem in proyectos.items()}
    Path(entorno["env"]["RATIFACT_CONFIG"]).write_text(json.dumps(datos), encoding="utf-8")


def _correr_report(entorno: dict, capsys, *, dias: int = 14, proyecto: str | None = None) -> str:
    from ratifact import cli
    log = _log_filas(entorno["tmp"] / "log" / "uso.jsonl",
                     [{"herramienta": "get_context", "resp_chars": 10, "proyecto": proyecto or "demo"}])
    args = ["report", "--log", str(log), "--days", str(dias)]
    if proyecto:
        args += ["--project", proyecto]
    cli.main(args)
    return capsys.readouterr().out


def _crear_memoria_sintetica(mem: Path) -> Path:
    """Five tasks covering linear flow, rework, Spanish v1 + rename, 1-commit no-data, and open task."""
    _init_mem(mem)
    # T-001: linear todo(4h) -> in_progress(2h) -> in_review(6h) -> merged
    _commit_tarea(mem, "tasks/T-001-lineal.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-lineal.md", "in_progress", "2026-06-01T04:00:00Z")
    _commit_tarea(mem, "tasks/T-001-lineal.md", "in_review", "2026-06-01T06:00:00Z")
    _commit_tarea(mem, "tasks/T-001-lineal.md", "merged", "2026-06-01T12:00:00Z")

    # T-002: rework todo(2h) -> in_progress(1h) -> in_review(4h) -> changes_requested(1h)
    #        -> in_progress(4h, with extra same-status commit) -> in_review(4h) -> merged
    #        totals: todo=2h, in_progress=5h, in_review=8h, changes_requested=1h
    _commit_tarea(mem, "tasks/T-002-rework.md", "todo", "2026-06-02T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "in_progress", "2026-06-02T02:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "in_review", "2026-06-02T03:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "changes_requested", "2026-06-02T07:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "in_progress", "2026-06-02T08:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "in_progress", "2026-06-02T11:00:00Z", cuerpo="amended notes")
    _commit_tarea(mem, "tasks/T-002-rework.md", "in_review", "2026-06-02T12:00:00Z")
    _commit_tarea(mem, "tasks/T-002-rework.md", "merged", "2026-06-02T16:00:00Z")

    # T-003: Spanish v1 statuses + rename tareas/ -> tasks/ with same normalized status mid-flight
    #        todo(6h) -> in_progress(3h) -> in_review(10h) -> merged
    _commit_tarea(mem, "tareas/T-003-v1.md", "pendiente", "2026-06-03T00:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-003-v1.md", "en_curso", "2026-06-03T06:00:00Z", clave_estado="estado")
    _git(mem, "mv", "tareas/T-003-v1.md", "tasks/T-003-v1.md")
    _commit_tarea(mem, "tasks/T-003-v1.md", "in_progress", "2026-06-03T07:00:00Z", mensaje="migrate v1 to v2")
    _commit_tarea(mem, "tasks/T-003-v1.md", "en_revision", "2026-06-03T09:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tasks/T-003-v1.md", "integrada", "2026-06-03T19:00:00Z", clave_estado="estado")

    # T-004: 1 commit only -> no data (excluded from durations & rework, counted in WIP todo)
    _commit_tarea(mem, "tasks/T-004-sola.md", "todo", "2026-06-04T00:00:00Z")

    # T-005: open task todo(10h) -> in_progress(ongoing 2h until AHORA = 2026-06-10T12:00:00Z)
    _commit_tarea(mem, "tasks/T-005-abierta.md", "todo", "2026-06-10T00:00:00Z")
    _commit_tarea(mem, "tasks/T-005-abierta.md", "in_progress", "2026-06-10T10:00:00Z")
    return mem


def test_flujo_completo_exacto(entorno, monkeypatch, capsys):
    """Criterion 9: linear, rework, Spanish v1 + rename, 1-commit no-data, and open task with exact stats."""
    from ratifact import informe_flujo
    mem = _crear_memoria_sintetica(entorno["tmp"] / "mem-demo")
    _configurar_proyectos(entorno, {"demo": mem})
    desde = AHORA - dt.timedelta(days=14)
    lineas = informe_flujo.seccion(desde, "demo", ahora=AHORA)
    assert lineas == [
        "  demo: 4 measured tasks · no data: 1",
        "    todo               median 5.0 h · mean 5.5 h · 4 tasks",
        "    in_progress        median 2.5 h · mean 3.0 h · 4 tasks (1 ongoing)",
        "    in_review          median 8.0 h · mean 8.0 h · 3 tasks  ← longest wait",
        "    changes_requested  median 1.0 h · mean 1.0 h · 1 task",
        "    rework: 1 of 4, 25 %",
        "    WIP: todo 1 · in_progress 1 · in_review 0 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ], "\n".join(lineas)
    assert "informative" in informe_flujo.NOTA.lower() and "constraint" in informe_flujo.NOTA.lower()

    # End-to-end via `ratifact report` CLI (no Spanish, no ADR/T/P ids, placed before Open pending)
    monkeypatch.setattr(informe_flujo, "_ahora", lambda: AHORA)
    salida = _correr_report(entorno, capsys, dias=400, proyecto="demo")
    assert "\nTask flow (time per status)\n" in salida
    assert salida.index("Delegation:") < salida.index("Task flow (time per status)") < salida.index("Open pending")
    bloque = salida.split("Task flow (time per status)\n", 1)[1].split("\nOpen pending", 1)[0]
    assert "  demo: 4 measured tasks · no data: 1" in bloque
    assert "in_review          median 8.0 h · mean 8.0 h · 3 tasks  ← longest wait" in bloque
    assert "    rework: 1 of 4, 25 %" in bloque
    assert "    WIP: todo 1 · in_progress 1 · in_review 0 · changes_requested 0" in bloque
    assert sin_citas(bloque) == [] and sin_espanol(bloque) == []


def test_renombre_archivo_con_slug_nuevo_y_reescritura_completa(entorno):
    """Follows both ordinary git renames (new slug) and tiny-file v1->v2 migration renames."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-ren")
    # Rename changing slug within tasks/
    _commit_tarea(mem, "tasks/T-001-viejo.md", "todo", "2026-06-01T00:00:00Z")
    _git(mem, "mv", "tasks/T-001-viejo.md", "tasks/T-001-nuevo.md")
    _commit_tarea(mem, "tasks/T-001-nuevo.md", "in_progress", "2026-06-01T03:00:00Z")
    _commit_tarea(mem, "tasks/T-001-nuevo.md", "merged", "2026-06-01T05:00:00Z")
    # Tiny file where 100% of lines change during tareas/ -> tasks/ move (git may report D+A)
    (mem / "tareas").mkdir(exist_ok=True)
    (mem / "tareas/T-002.md").write_text("---\nestado: pendiente\n---\n", encoding="utf-8")
    _git(mem, "add", "tareas/T-002.md")
    _git(mem, "commit", "-q", "-m", "v1", fecha="2026-06-02T00:00:00Z")
    (mem / "tareas/T-002.md").unlink()
    (mem / "tasks/T-002.md").write_text("---\nstatus: in_progress\n---\nnew body\n", encoding="utf-8")
    _git(mem, "add", "-A")
    _git(mem, "commit", "-q", "-m", "v2", fecha="2026-06-02T05:00:00Z")
    (mem / "tasks/T-002.md").write_text("---\nstatus: merged\n---\nnew body\n", encoding="utf-8")
    _git(mem, "add", "tasks/T-002.md")
    _git(mem, "commit", "-q", "-m", "done", fecha="2026-06-02T09:00:00Z")

    _configurar_proyectos(entorno, {"ren": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "ren", ahora=AHORA)
    assert "  ren: 2 measured tasks · no data: 0" in lineas
    # todo: [3h, 5h] -> median 4.0h, mean 4.0h; in_progress: [2h, 4h] -> median 3.0h, mean 3.0h
    assert "    todo               median 4.0 h · mean 4.0 h · 2 tasks  ← longest wait" in lineas
    assert "    in_progress        median 3.0 h · mean 3.0 h · 2 tasks" in lineas


def test_failed_y_discarded_cierran_estado_anterior(entorno):
    """`failed` and `discarded` terminate the preceding stay and do not count as WIP or ongoing."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-fin")
    # T-001: todo(1h) -> in_progress(2h) -> failed(5h ignored) -> in_progress(4h) -> in_review(3h) -> merged
    _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_progress", "2026-06-01T01:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "failed", "2026-06-01T03:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_progress", "2026-06-01T08:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_review", "2026-06-01T12:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "merged", "2026-06-01T15:00:00Z")
    # T-002: todo(3h) -> in_progress(4h) -> fallida (Spanish failed, stops in_progress)
    _commit_tarea(mem, "tasks/T-002-b.md", "pendiente", "2026-06-02T00:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tasks/T-002-b.md", "en_curso", "2026-06-02T03:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tasks/T-002-b.md", "fallida", "2026-06-02T07:00:00Z", clave_estado="estado")
    # T-003: todo(2h) -> descartada (Spanish discarded)
    _commit_tarea(mem, "tasks/T-003-c.md", "pendiente", "2026-06-03T00:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tasks/T-003-c.md", "descartada", "2026-06-03T02:00:00Z", clave_estado="estado")

    _configurar_proyectos(entorno, {"fin": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "fin", ahora=AHORA)
    assert "  fin: 3 measured tasks · no data: 0" in lineas
    # todo: [1, 3, 2] -> median 2.0, mean 2.0; in_progress: [6, 4] -> median 5.0, mean 5.0 (no ongoing!)
    assert "    todo               median 2.0 h · mean 2.0 h · 3 tasks" in lineas
    assert "    in_progress        median 5.0 h · mean 5.0 h · 2 tasks" in lineas
    assert not any(l.startswith("    in_progress") and "longest wait" in l for l in lineas)
    assert "    in_review          median 3.0 h · mean 3.0 h · 1 task  ← longest wait" in lineas
    assert "    WIP: todo 0 · in_progress 0 · in_review 0 · changes_requested 0" in lineas


def test_varios_commits_sin_cambio_de_estado_son_sin_datos(entorno):
    """Two commits with identical normalized status mean 0 transitions -> no data, excluded from durations & rework."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-sin-cambio")
    _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-02T00:00:00Z", cuerpo="amended")

    _configurar_proyectos(entorno, {"s": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "s", ahora=AHORA)
    assert "  s: 0 measured tasks · no data: 1" in lineas
    assert "    todo               — · 0 tasks" in lineas
    assert "    rework: —" in lineas
    assert "    WIP: todo 1 · in_progress 0 · in_review 0 · changes_requested 0" in lineas
    assert not any("longest wait" in l for l in lineas[:-1])


def test_memoria_sin_git_informa_sin_datos_y_wip(entorno):
    """A memory without git history excludes all tasks as `no data: N` while still counting WIP."""
    from ratifact import informe_flujo
    mem = entorno["tmp"] / "mem-nogit"
    (mem / "tasks").mkdir(parents=True)
    (mem / "tasks/T-001-a.md").write_text("---\nid: T-001\nstatus: todo\n---\n", encoding="utf-8")
    (mem / "tasks/T-002-b.md").write_text("---\nid: T-002\nstatus: in_review\n---\n", encoding="utf-8")
    (mem / "tasks/T-003-c.md").write_text("---\nid: T-003\nstatus: merged\n---\n", encoding="utf-8")

    _configurar_proyectos(entorno, {"nogit": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "nogit", ahora=AHORA)
    assert "  nogit: 0 measured tasks · no data: 3" in lineas
    assert "    rework: —" in lineas
    assert "    WIP: todo 1 · in_progress 0 · in_review 1 · changes_requested 0" in lineas
    assert not any("longest wait" in l for l in lineas[:-1])


def test_formato_en_dias_solo_si_mediana_supera_48h(entorno):
    """When median > 48 h, both median and mean render in days with 1 decimal; 48.0 h stays in hours."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-dias")
    # todo: 3 tasks with [36h, 72h, 72h] -> median 72h (>48 -> 3.0 d), mean 60h (2.5 d)
    # in_progress: 1 task with 48h (== 48 -> stays 48.0 h!)
    _commit_tarea(mem, "tasks/T-001.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001.md", "in_progress", "2026-06-02T12:00:00Z")   # todo 36h
    _commit_tarea(mem, "tasks/T-001.md", "merged", "2026-06-04T12:00:00Z")        # in_progress 48h

    _commit_tarea(mem, "tasks/T-002.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-002.md", "merged", "2026-06-04T00:00:00Z")        # todo 72h

    _commit_tarea(mem, "tasks/T-003.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-003.md", "merged", "2026-06-04T00:00:00Z")        # todo 72h

    _configurar_proyectos(entorno, {"dias": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "dias", ahora=AHORA)
    assert "    todo               median 3.0 d · mean 2.5 d · 3 tasks  ← longest wait" in lineas
    assert "    in_progress        median 48.0 h · mean 48.0 h · 1 task" in lineas


def test_filtro_days_y_project_y_wip_tiempo_real(entorno):
    """`--days` includes a task if any transition is in range; WIP always counts all currently open tasks."""
    from ratifact import informe_flujo
    mem_a = _init_mem(entorno["tmp"] / "mem-a")
    mem_b = _init_mem(entorno["tmp"] / "mem-b")

    # alpha T-001: completely outside 7-day window (May 1 -> May 2)
    _commit_tarea(mem_a, "tasks/T-001.md", "todo", "2026-05-01T00:00:00Z")
    _commit_tarea(mem_a, "tasks/T-001.md", "merged", "2026-05-02T00:00:00Z")
    # alpha T-002: open task whose last transition was 25 days ago -> excluded from 7-day stats, INCLUDED in WIP!
    _commit_tarea(mem_a, "tasks/T-002.md", "todo", "2026-05-10T00:00:00Z")
    _commit_tarea(mem_a, "tasks/T-002.md", "in_progress", "2026-05-15T00:00:00Z")
    # alpha T-003: started 20 days ago, merged 2 days ago -> transition falls in 7-day window, INCLUDED!
    _commit_tarea(mem_a, "tasks/T-003.md", "todo", "2026-05-20T00:00:00Z")
    _commit_tarea(mem_a, "tasks/T-003.md", "in_progress", "2026-05-21T00:00:00Z")  # todo 24h
    _commit_tarea(mem_a, "tasks/T-003.md", "merged", "2026-06-08T00:00:00Z")       # in_progress 18d

    # beta T-001: recent, should be excluded when filtering --project alpha
    _commit_tarea(mem_b, "tasks/T-001.md", "todo", "2026-06-08T00:00:00Z")
    _commit_tarea(mem_b, "tasks/T-001.md", "merged", "2026-06-08T02:00:00Z")

    _configurar_proyectos(entorno, {"alpha": mem_a, "beta": mem_b})
    desde_7 = AHORA - dt.timedelta(days=7)
    solo_a = informe_flujo.seccion(desde_7, "alpha", ahora=AHORA)
    texto_a = "\n".join(solo_a)
    assert "  alpha: 1 measured task · no data: 0" in solo_a
    assert "beta:" not in texto_a
    # T-003 had todo=24h and in_progress=18d; T-002 is NOT in durations but IS in WIP!
    assert "    todo               median 24.0 h · mean 24.0 h · 1 task  ← longest wait" in solo_a
    assert "    in_progress        median 18.0 d · mean 18.0 d · 1 task" in solo_a
    assert not any(l.startswith("    in_progress") and "longest wait" in l for l in solo_a)
    assert "    WIP: todo 0 · in_progress 1 · in_review 0 · changes_requested 0" in solo_a

    todos = "\n".join(informe_flujo.seccion(desde_7, None, ahora=AHORA))
    assert "  alpha:" in todos and "  beta:" in todos


def test_solo_lectura_git_limpio_y_sin_commits_nuevos(entorno, capsys):
    """Criterion 8: running `ratifact report` leaves every memory's git status clean and adds no commits."""
    mem = _crear_memoria_sintetica(entorno["tmp"] / "mem-ro")
    _configurar_proyectos(entorno, {"demo": mem})
    head_antes = _git(mem, "rev-parse", "HEAD").stdout.strip()
    conteo_antes = _git(mem, "rev-list", "--count", "HEAD").stdout.strip()
    assert _git(mem, "status", "--porcelain").stdout == ""

    salida = _correr_report(entorno, capsys, dias=400, proyecto="demo")
    assert "Task flow (time per status)" in salida

    assert _git(mem, "status", "--porcelain").stdout == ""
    assert _git(mem, "rev-parse", "HEAD").stdout.strip() == head_antes
    assert _git(mem, "rev-list", "--count", "HEAD").stdout.strip() == conteo_antes
    assert not (mem / ".git" / "index.lock").exists()


def test_workers_rework_intacto_con_flujo(srv, proyecto, entorno, capsys):
    """Criterion 5: existing Workers rework indicator in Delegation is untouched by the new Task flow section."""
    from test_delegacion import _en_curso
    from test_workers_adr041 import cliente
    with cliente("claude-code", "2"):
        _en_curso(srv, "T-001")
        srv.update_task(project="demo", id="T-001", status="in_review",
                        result="Workers: write/sonnet×1, verify/sonnet×1, rework: write×1 — note: x")
    salida = _correr_report(entorno, capsys, dias=14, proyecto="demo")
    assert "rework: with rework 1 of 1 measurable delegated · rate 100 % · resends write×1 · escalations 0" in salida
    assert "Task flow (time per status)" in salida
    bloque = salida.split("Task flow (time per status)\n", 1)[1].split("\nOpen pending", 1)[0]
    assert "    rework: 0 of 1, 0 %" in bloque
    assert "    WIP: todo 0 · in_progress 0 · in_review 1 · changes_requested 0" in bloque


def test_memoria_v1_sin_migrar_con_devuelta(entorno):
    """Unmigrated v1 memory (`tareas/`, Spanish keys and `devuelta`) translates cleanly to v2 flow metrics."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-v1")
    _commit_tarea(mem, "tareas/T-001.md", "pendiente", "2026-06-05T00:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-001.md", "en_curso", "2026-06-05T02:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-001.md", "en_revision", "2026-06-05T05:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-001.md", "devuelta", "2026-06-05T06:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-001.md", "en_curso", "2026-06-05T10:00:00Z", clave_estado="estado")
    _commit_tarea(mem, "tareas/T-001.md", "integrada", "2026-06-05T11:00:00Z", clave_estado="estado")

    _configurar_proyectos(entorno, {"v1": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "v1", ahora=AHORA)
    assert "  v1: 1 measured task · no data: 0" in lineas
    # todo 2h, in_progress 3+1=4h, in_review 1h, changes_requested 4h
    assert "    todo               median 2.0 h · mean 2.0 h · 1 task" in lineas
    assert "    in_progress        median 4.0 h · mean 4.0 h · 1 task" in lineas
    assert not any(l.startswith("    in_progress") and "longest wait" in l for l in lineas)
    assert "    in_review          median 1.0 h · mean 1.0 h · 1 task" in lineas
    assert "    changes_requested  median 4.0 h · mean 4.0 h · 1 task  ← longest wait" in lineas
    assert "    rework: 1 of 1, 100 %" in lineas
    assert "    WIP: todo 0 · in_progress 0 · in_review 0 · changes_requested 0" in lineas




def test_marca_no_aparece_si_solo_in_progress_tiene_tiempo(entorno):
    """No queue status has median > 0 (todo 0 h) while in_progress has time: no mark at all."""
    from ratifact import informe_flujo
    mem = _init_mem(entorno["tmp"] / "mem-solo-ejecucion")
    _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "in_progress", "2026-06-01T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-a.md", "merged", "2026-06-01T06:00:00Z")

    _configurar_proyectos(entorno, {"ej": mem})
    lineas = informe_flujo.seccion(AHORA - dt.timedelta(days=14), "ej", ahora=AHORA)
    assert lineas == [
        "  ej: 1 measured task · no data: 0",
        "    todo               median 0.0 h · mean 0.0 h · 1 task",
        "    in_progress        median 6.0 h · mean 6.0 h · 1 task",
        "    in_review          — · 0 tasks",
        "    changes_requested  — · 0 tasks",
        "    rework: 0 of 1, 0 %",
        "    WIP: todo 0 · in_progress 0 · in_review 0 · changes_requested 0",
        f"  {informe_flujo.NOTA}",
    ], "\n".join(lineas)
