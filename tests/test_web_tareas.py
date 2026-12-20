"""`ratifact web` /tasks: open tasks of every project grouped by status, since when, project filter and warnings."""
from __future__ import annotations

import pytest

from ratifact import panel_datos, panel_html, panel_tareas
from ratifact.panel_tareas import FilaTarea
from web_comun import (AVISOS_ESPERADOS, CSP, _commit, _pedir, _proyecto_git, _registro,  # noqa: F401
                       con_problemas, hoy, puerto, sano)

NO_ENCONTRADO = panel_html.error(404, "Not found.")


def _tarea(mem, n: int, estado: str, titulo: str | None = None) -> None:
    _registro(mem, "tasks", f"T-{n:03d}-x.md", {"id": f"T-{n:03d}", "title": titulo or f"Tarea {n}",
                                                "status": estado, "date": "2026-11-20"})


def _historia(mem, n: int, pasos: list[tuple[str, str]]) -> None:
    for estado, dia in pasos:
        _tarea(mem, n, estado)
        _commit(mem, f"{dia}T12:00:00+00:00", f"T-{n:03d} {estado}")


def _fila(proyecto: str, n: int, titulo: str, estado: str, desde: str) -> FilaTarea:
    return FilaTarea(proyecto, f"T-{n:03d}", titulo, estado, desde)


@pytest.fixture
def abiertas(sano, entorno):
    """'sano' (T-001 in_review, T-002 in_progress from the fixture) plus 'otro' with git history of its own."""
    for n in (20, 21, 22):                     # three todo: oldest first, "no data" last
        _tarea(sano, n, "todo")
        _commit(sano, f"2026-12-{32 - n:02d}T12:00:00+00:00", f"T-{n:03d}")
    _tarea(sano, 30, "merged")
    _tarea(sano, 31, "discarded")
    _tarea(sano, 32, "failed")
    _commit(sano, "2026-12-15T12:00:00+00:00", "resto")
    _tarea(sano, 23, "todo")                   # on disk, never committed: no data
    otro = _proyecto_git(entorno, "otro")
    _historia(otro, 5, [("todo", "2026-12-01"), ("in_progress", "2026-12-05")])
    _historia(otro, 6, [("todo", "2026-12-02")])
    return otro


def test_grupos_en_orden_con_total_y_desde(abiertas, hoy):
    v = panel_tareas.vista(hoy=hoy)
    assert [(e, len(f)) for e, f in v.grupos] == [("todo", 5), ("in_progress", 2), ("in_review", 1),
                                                  ("changes_requested", 0), ("failed", 1)]
    assert v.proyectos == ["otro", "sano"]


def test_orden_dentro_del_grupo_mas_antiguas_primero_y_no_data_al_final(abiertas, hoy):
    todo = dict(panel_tareas.vista(hoy=hoy).grupos)["todo"]
    assert [(f.proyecto, f.id, f.desde) for f in todo] == [
        ("otro", "T-006", "2026-12-02 · 17 days"), ("sano", "T-022", "2026-12-10 · 9 days"),
        ("sano", "T-021", "2026-12-11 · 8 days"), ("sano", "T-020", "2026-12-12 · 7 days"),
        ("sano", "T-023", "no data")]
    assert [f.id for f in dict(panel_tareas.vista(hoy=hoy).grupos)["in_progress"]] == ["T-005", "T-002"]


def test_pagina_agrupa_y_excluye_cerradas(abiertas, puerto):
    estado, cab, cuerpo = _pedir(puerto, ruta="/tasks")
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    posiciones = [cuerpo.index(f"<h2>{t} ({n})</h2>") for t, n in (("todo", 5), ("in_progress", 2), ("in_review", 1), ("changes_requested", 0),
                                                         ("failed", 1))]
    assert posiciones == sorted(posiciones)
    assert ('<tr><td><a href="/p/otro">otro</a></td><td><a href="/p/otro/T-006">T-006</a></td><td>Tarea 6</td>'
            "<td>2026-12-02 · 17 days</td></tr>") in cuerpo
    assert '<h2>changes_requested (0)</h2>\n<p class="vacio">No tasks.</p>' in cuerpo
    assert "T-030" not in cuerpo and "T-031" not in cuerpo
    assert '<a href="/tasks?project=otro">otro</a>' in cuerpo and "<strong>All projects</strong>" in cuerpo


def test_estado_desconocido_va_en_un_grupo_aparte(sano, hoy, puerto):
    _tarea(sano, 40, "bloqueada")
    _tarea(sano, 41, "")
    v = panel_tareas.vista(hoy=hoy)
    assert v.grupos[-1] == ("other", [_fila("sano", 40, "Tarea 40", "bloqueada", "no data"),
                                      _fila("sano", 41, "Tarea 41", "", "no data")])
    cuerpo = _pedir(puerto, ruta="/tasks")[2]
    assert "<h2>Other statuses (2)</h2>" in cuerpo
    assert '<td>Tarea 40</td><td>bloqueada</td><td>no data</td></tr>' in cuerpo
    assert '<td>Tarea 41</td><td>(none)</td><td>no data</td></tr>' in cuerpo


def test_sin_tareas_abiertas_cada_grupo_lo_dice(entorno, srv, hoy, puerto):
    _proyecto_git(entorno, "vacio")
    cuerpo = _pedir(puerto, ruta="/tasks")[2]
    assert cuerpo.count("No tasks.") == 5 and "<h2>todo (0)</h2>" in cuerpo and "Other statuses" not in cuerpo


def test_estado_del_archivo_distinto_del_historial_no_data(sano, hoy):
    _historia(sano, 50, [("in_progress", "2026-12-01")])
    _tarea(sano, 50, "in_review")
    assert dict(panel_tareas.vista(hoy=hoy).grupos)["in_review"][-1] == _fila("sano", 50, "Tarea 50", "in_review",
                                                                              "no data")


def test_misma_fecha_que_la_bandeja_para_la_misma_tarea(sano, hoy):          # criterion 12
    _historia(sano, 60, [("todo", "2026-12-01"), ("in_progress", "2026-12-05"), ("in_review", "2026-12-10"),
                         ("in_review", "2026-12-12")])
    bandeja = next(f for f in panel_datos.bandeja(hoy).tareas if f.id == "T-060")
    tarea = next(f for f in dict(panel_tareas.vista(hoy=hoy).grupos)["in_review"] if f.id == "T-060")
    assert bandeja.fecha == tarea.desde == "2026-12-10 · 9 days"


def test_filtro_por_proyecto(abiertas, puerto):
    estado, _, cuerpo = _pedir(puerto, ruta="/tasks?project=otro")
    assert estado == 200
    assert "<h2>todo (1)</h2>" in cuerpo and "<h2>in_progress (1)</h2>" in cuerpo and "T-020" not in cuerpo
    assert '<a href="/tasks">All projects</a>' in cuerpo and "<strong>otro</strong>" in cuerpo
    assert '<a href="/tasks?project=sano">sano</a>' in cuerpo and '<a href="/tasks?project=otro">' not in cuerpo


@pytest.mark.parametrize("ruta,estado", [("/tasks?project=nadie", 404), ("/tasks?project=%ff", 404),
                                         ("/tasks?project=%E0%A4%A", 404), ("/tasks?project=otro&project=nadie", 200),
                                         ("/tasks?project=nadie&project=otro", 404), ("/tasks?project=", 200),
                                         ("/tasks?project", 200), ("/tasks?x=1", 200), ("/tasks?project=%00", 404),
                                         ("/tasks?project=%3Cscript%3E", 404), ("/tasks/", 404), ("/tasks/x", 404)])
def test_parametros_raros_sin_error_interno_ni_eco(abiertas, puerto, ruta, estado):
    s, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert s == estado
    if s == 404:
        assert cuerpo == NO_ENCONTRADO


def test_texto_de_tareas_escapado(sano, puerto):
    _tarea(sano, 70, "todo", "<script>alert(1)</script>")
    cuerpo = _pedir(puerto, ruta="/tasks")[2]
    assert "<script" not in cuerpo and "&lt;script&gt;alert(1)&lt;/script&gt;" in cuerpo


def test_avisos_de_proyectos_no_leidos_como_en_la_bandeja(con_problemas, puerto):
    cuerpo = _pedir(puerto, ruta="/tasks")[2]
    assert "<h2>Projects not read (5)</h2>" in cuerpo
    for a in AVISOS_ESPERADOS:
        assert f'<li><strong><a href="/p/{a.proyecto}">{a.proyecto}</a></strong>: {panel_html._e(a.motivo)}</li>' in cuerpo
    filtrado = _pedir(puerto, ruta="/tasks?project=falta")[2]
    assert "<h2>Projects not read (1)</h2>" in filtrado and "memory folder not found" in filtrado


@pytest.mark.parametrize("contenido", ["{no es json", "[]"])
def test_sin_configuracion_valida_lo_dice(entorno, srv, puerto, contenido):
    from pathlib import Path
    Path(entorno["env"]["RATIFACT_CONFIG"]).write_text(contenido, encoding="utf-8")
    estado, _, cuerpo = _pedir(puerto, ruta="/tasks")
    assert estado == 200 and ("could not be read" in cuerpo or "is not a JSON object" in cuerpo)
    assert _pedir(puerto, ruta="/tasks?project=x")[0] == 404
