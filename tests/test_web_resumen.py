"""`ratifact web` home page: next actions, active objectives and last activity per project."""
from __future__ import annotations

import subprocess

import pytest

from ratifact import panel_resumen
from ratifact.panel_resumen import Accion, AccionesProyecto, Actividad, Objetivo
from web_comun import (_agregar_proyecto, _commit, _memoria_v2, _pedir, _proyecto_git, _registro,  # noqa: F401
                       con_problemas, hoy, puerto, sano)


def _pendiente(mem, n: int, kind="actionable", status="open", siguiente="paso") -> None:
    _registro(mem, "pending", f"P-{n:03d}-x.md", {"id": f"P-{n:03d}", "title": f"Tema {n}", "status": status,
                                                  "date": "2026-11-01", "kind": kind, "next": siguiente})


def _fila_accion(proyecto: str, n: int, siguiente: str) -> str:
    return (f'<tr><td><a href="/p/{proyecto}">{proyecto}</a></td><td><a href="/p/{proyecto}/P-{n:03d}">P-{n:03d}</a>'
            f"</td><td>Tema {n}</td><td>{siguiente}</td></tr>")


def test_orden_de_las_secciones_y_enlace_a_tasks(sano, puerto):
    cuerpo = _pedir(puerto)[2]
    marcas = ["<form", "<h2>Proposed decisions (1)</h2>", "<h2>Tasks in review (1)</h2>",
              "<h2>Waiting items past their review date (1)</h2>", "<h2>Next actions (1)</h2>",
              "<h2>Active objectives (0)</h2>", "<h2>Projects (1)</h2>"]
    posiciones = [cuerpo.index(m) for m in marcas]
    assert posiciones == sorted(posiciones)
    assert '<a href="/tasks">Open tasks</a>' in cuerpo
    assert '<h2>Active objectives (0)</h2>\n<p class="vacio">No active objectives.</p>' in cuerpo


def test_proximas_acciones_tope_por_proyecto_total_y_clases(sano, entorno, hoy, puerto):
    for n in (10, 11, 12, 13):
        _pendiente(sano, n, siguiente=f"paso {n}")
    _pendiente(sano, 20, status="closed")
    _pendiente(sano, 21, kind="incubated")
    _pendiente(sano, 22, kind="waiting")
    otro = _proyecto_git(entorno, "otro")
    _pendiente(otro, 5, siguiente="<b>otro</b>")
    r = panel_resumen.resumen(hoy)
    assert r.acciones == [
        AccionesProyecto("otro", [Accion("P-005", "Tema 5", "<b>otro</b>")], 1),
        AccionesProyecto("sano", [Accion("P-013", "Tema 13", "paso 13"), Accion("P-012", "Tema 12", "paso 12"),
                                  Accion("P-011", "Tema 11", "paso 11")], 5)]
    cuerpo = _pedir(puerto)[2]
    assert "<h2>Next actions (6)</h2>" in cuerpo
    assert _fila_accion("sano", 13, "paso 13") in cuerpo and _fila_accion("sano", 11, "paso 11") in cuerpo
    assert _fila_accion("otro", 5, "&lt;b&gt;otro&lt;/b&gt;") in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td></td><td><a href="/p/sano">2 more</a></td><td></td></tr>'
            in cuerpo)
    assert cuerpo.count("more</a>") == 1
    for oculto in ("P-010", "P-020", "P-021", "P-022", "Tema 22"):
        assert oculto not in cuerpo.split("<h2>Next actions")[1].split("<h2>Active")[0]


def test_sin_acciones_lo_dice(sano, puerto):
    (sano / "pending" / "P-003-accion.md").unlink()
    assert '<h2>Next actions (0)</h2>\n<p class="vacio">No open actionable items.</p>' in _pedir(puerto)[2]


def _objetivos(sano, entorno) -> None:
    _registro(sano, "objectives", "OBJ-001-meta.md", {"id": "OBJ-001", "title": "Meta uno", "status": "active",
                                                      "metric": "50 <b>clientes</b> al mes"})
    _registro(sano, "objectives", "OBJ-002-lograda.md", {"id": "OBJ-002", "title": "Lograda", "status": "achieved",
                                                         "metric": "x"})
    _registro(sano, "objectives", "OBJ-003-vacia.md", {"id": "OBJ-003", "title": "Sin tareas", "status": "active"})
    vinculos = [(10, "todo", "obj-1"), (11, "in_review", "OBJ-001"), (12, "merged", "OBJ-001"),
                (13, "discarded", "OBJ-1"), (14, "todo", "OBJ-002"), (15, "in_progress", "OBJ-009"),
                (16, "failed", "OBJ-001"), (17, "merged", "")]
    for n, estado, obj in vinculos:
        meta = {"id": f"T-{n:03d}", "title": f"Tarea {n}", "status": estado, "date": "2026-12-01"}
        if obj:
            meta["objective"] = obj
        _registro(sano, "tasks", f"T-{n:03d}-x.md", meta)
    mencion = _registro(sano, "tasks", "T-018-x.md", {"id": "T-018", "title": "Menciona", "status": "todo"})
    mencion.write_text(mencion.read_text(encoding="utf-8") + "Aporta a OBJ-001 y OBJ-003.\n", encoding="utf-8")
    otro = _proyecto_git(entorno, "otro")
    _registro(otro, "objectives", "OBJ-001-propia.md", {"id": "OBJ-001", "title": "Propia", "status": "active",
                                                        "metric": "m"})


def test_objetivos_activos_con_tareas_vinculadas(sano, entorno, hoy, puerto):
    _objetivos(sano, entorno)
    assert panel_resumen.resumen(hoy).objetivos == [
        Objetivo("otro", "OBJ-001", "Propia", "m", 0, 0, 0),
        Objetivo("sano", "OBJ-001", "Meta uno", "50 <b>clientes</b> al mes", 3, 1, 1),
        Objetivo("sano", "OBJ-003", "Sin tareas", "", 0, 0, 0)]
    cuerpo = _pedir(puerto)[2]
    assert "<h2>Active objectives (3)</h2>" in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td><a href="/p/sano/OBJ-001">OBJ-001</a></td><td>Meta uno</td>'
            "<td>50 &lt;b&gt;clientes&lt;/b&gt; al mes</td><td>3 open, 1 merged, 1 discarded</td></tr>") in cuerpo
    assert cuerpo.count("<td>no linked tasks</td>") == 2
    assert "OBJ-002" not in cuerpo and "%" not in cuerpo.split("<h2>Active objectives")[1].split("<h2>Projects")[0]


def test_proyectos_orden_fecha_dias_y_asunto_escapado(sano, entorno, hoy, puerto):
    _commit(sano, "2026-12-10T12:00:00+00:00", "T-001 <i>cambio</i> & mas")
    _proyecto_git(entorno, "zeta", "2026-12-18T12:00:00+00:00", "ultimo")
    _proyecto_git(entorno, "sin_commits")
    _agregar_proyecto(entorno, "sin_git", entorno["base"] / "no-existe", _memoria_v2(entorno["base"] / "sg"))
    roto = _proyecto_git(entorno, "roto", "2026-12-17T12:00:00+00:00")
    (roto / ".git" / "HEAD").write_text("basura\n", encoding="utf-8")
    assert panel_resumen.resumen(hoy).actividad == [
        Actividad("zeta", "2026-12-18 · 1 day", "ultimo"),
        Actividad("sano", "2026-12-10 · 9 days", "T-001 <i>cambio</i> & mas"),
        Actividad("roto", "no data", ""), Actividad("sin_commits", "no data", ""), Actividad("sin_git", "no data", "")]
    cuerpo = _pedir(puerto)[2]
    assert "<h2>Projects (5)</h2>" in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td>2026-12-10 · 9 days</td>'
            "<td>T-001 &lt;i&gt;cambio&lt;/i&gt; &amp; mas</td></tr>") in cuerpo
    assert '<tr><td><a href="/p/roto">roto</a></td><td>no data</td><td></td></tr>' in cuerpo
    assert "<i>cambio</i>" not in cuerpo


def test_proyectos_que_no_se_leen_tambien_tienen_fila(con_problemas, puerto):
    cuerpo = _pedir(puerto)[2]
    assert "<h2>Projects (7)</h2>" in cuerpo
    fila_falta = '<tr><td><a href="/p/falta">falta</a></td><td>no data</td><td></td></tr>'
    assert fila_falta in cuerpo


def test_ultima_actividad_pide_solo_un_commit(sano, hoy, monkeypatch):
    llamadas = []
    original = subprocess.run
    monkeypatch.setattr(panel_resumen.subprocess, "run", lambda cmd, **k: llamadas.append(cmd) or original(cmd, **k))
    panel_resumen.resumen(hoy)
    assert len(llamadas) == 1 and "-1" in llamadas[0] and "--no-optional-locks" in llamadas[0]


def test_las_secciones_nuevas_no_cambian_los_tres_grupos(sano, puerto):
    cuerpo = _pedir(puerto)[2]
    assert ('<td class="id"><a href="/p/sano/T-001">T-001</a></td><td>Tarea en revisión</td>'
            '<td class="fecha">no data</td></tr>') in cuerpo


@pytest.mark.parametrize("error", [OSError("sin git"), subprocess.TimeoutExpired("git", 10), ValueError("x")])
def test_git_que_falla_al_ejecutarse_es_no_data_sin_error(sano, hoy, monkeypatch, error):
    def falla(*a, **k):
        raise error
    monkeypatch.setattr(panel_resumen.subprocess, "run", falla)
    assert panel_resumen.resumen(hoy).actividad == [Actividad("sano", "no data", "")]
