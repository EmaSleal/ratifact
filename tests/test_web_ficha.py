"""`ratifact web`: project page (/p/<project>) and record page (/p/<project>/<id>), read-only and read from disk on
every request: INDEX.md, active objectives, open tasks, open items and decisions, and each record shown whole as
text. Names with any character work through URL encoding."""
from __future__ import annotations

import time

import pytest

from ratifact import panel_ficha, panel_html
from web_comun import (AVISOS_ESPERADOS, CSP, _agregar_proyecto, _inactivas, _memoria_v2, _pedir,  # noqa: F401
                       _registro, con_problemas, hoy, puerto, sano)


@pytest.fixture
def rico(sano):
    """'sano' plus INDEX.md, objectives, closed tasks, more decisions and pending items."""
    (sano / "INDEX.md").write_text("# Índice\n\nEstado <real> & más.\n", encoding="utf-8")
    _registro(sano, "objectives", "OBJ-001-activo.md",
              {"id": "OBJ-001", "title": "Objetivo activo", "status": "active", "metric": "tiempo < 1 s"})
    _registro(sano, "objectives", "OBJ-002-cerrado.md",
              {"id": "OBJ-002", "title": "Objetivo cerrado", "status": "achieved", "metric": "m"})
    _registro(sano, "tasks", "T-003-fusionada.md", {"id": "T-003", "title": "Fusionada", "status": "merged"})
    _registro(sano, "tasks", "T-004-descartada.md", {"id": "T-004", "title": "Descartada", "status": "discarded"})
    _registro(sano, "tasks", "T-005-pendiente.md", {"id": "T-005", "title": "Por hacer", "status": "todo"})
    _registro(sano, "decisions", "ADR-003-rechazada.md", {"id": "ADR-003", "title": "Rechazada", "status": "rejected"})
    _registro(sano, "decisions", "ADR-004-otra.md", {"id": "ADR-004", "title": "Otra propuesta", "status": "proposed"})
    return sano


def test_ficha_datos(rico):
    f = panel_ficha.ficha("sano")
    assert (f.proyecto, f.motivo, f.aviso_indice) == ("sano", "", "")
    assert f.indice == "# Índice\n\nEstado <real> & más.\n"
    assert [(r.id, r.metric) for r in f.objetivos] == [("OBJ-001", "tiempo < 1 s")]
    assert [(r.id, r.estado) for r in f.tareas] == [("T-001", "in_review"), ("T-002", "in_progress"),
                                                    ("T-005", "todo")]
    assert [(r.id, r.kind, r.next) for r in f.pendientes] == [("P-001", "waiting", ""), ("P-002", "waiting", ""),
                                                              ("P-003", "actionable", "x")]
    assert [(r.id, r.estado) for r in f.decisiones] == [("ADR-001", "proposed"), ("ADR-004", "proposed"),
                                                        ("ADR-002", "accepted"), ("ADR-003", "rejected")]


def test_ficha_pagina(rico, puerto):
    estado, cab, cuerpo = _pedir(puerto, ruta="/p/sano")
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    assert '<p class="nav"><a href="/">&larr; Inbox</a></p>\n<h1>sano</h1>' in cuerpo
    assert "<h2>INDEX.md</h2>\n<pre># Índice\n\nEstado &lt;real&gt; &amp; más.\n</pre>" in cuerpo
    assert ('<h2>Active objectives (1)</h2>\n<table>\n<tr><th>Id</th><th>Title</th><th>Metric</th></tr>\n'
            '<tr><td><a href="/p/sano/OBJ-001">OBJ-001</a></td><td>Objetivo activo</td>'
            '<td>tiempo &lt; 1 s</td></tr>\n</table>') in cuerpo
    assert "<h2>Open tasks (3)</h2>" in cuerpo
    assert '<tr><td><a href="/p/sano/T-005">T-005</a></td><td>Por hacer</td><td>todo</td></tr>' in cuerpo
    assert ("<h2>Open items (3)</h2>\n<table>\n<tr><th>Id</th><th>Title</th><th>Class</th><th>Next step</th></tr>"
            in cuerpo)
    assert '<tr><td><a href="/p/sano/P-003">P-003</a></td><td>Accionable</td><td>actionable</td><td>x</td></tr>' \
        in cuerpo
    assert "<h2>Decisions (4)</h2>" in cuerpo
    assert cuerpo.index("/p/sano/ADR-004") < cuerpo.index("/p/sano/ADR-002") < cuerpo.index("/p/sano/ADR-003")
    for oculto in ("OBJ-002", "T-003", "T-004", "P-004"):
        assert oculto not in cuerpo


def test_ficha_grupos_vacios_y_sin_index(entorno, srv, puerto):
    mem = _memoria_v2(entorno["base"] / ".ratifact" / "vacio")
    _agregar_proyecto(entorno, "vacio", entorno["base"] / "no-existe", mem)
    cuerpo = _pedir(puerto, ruta="/p/vacio")[2]
    assert '<h2>INDEX.md</h2>\n<p class="vacio">This project has no INDEX.md.</p>' in cuerpo
    for titulo, vacio in (("Active objectives", "No active objectives."), ("Open tasks", "No open tasks."),
                          ("Open items", "No open items."), ("Decisions", "No decisions.")):
        assert f'<h2>{titulo} (0)</h2>\n<p class="vacio">{vacio}</p>' in cuerpo


@pytest.mark.parametrize("nombre,codificado", [("con_guion", "con_guion"), ("con espacio", "con%20espacio"),
                                               ("acentuación", "acentuaci%C3%B3n"), ("a&b", "a%26b"),
                                               ("<x>", "%3Cx%3E")])
def test_nombres_raros_por_url(entorno, srv, puerto, nombre, codificado):
    mem = _memoria_v2(entorno["base"] / ".ratifact" / "raro")
    _registro(mem, "decisions", "ADR-001-r.md", {"id": "ADR-001", "title": "R", "status": "proposed"})
    _agregar_proyecto(entorno, nombre, entorno["base"] / "no-existe", mem)
    e = panel_html._e(nombre)
    bandeja = _pedir(puerto)[2]
    assert f'<td><a href="/p/{codificado}">{e}</a></td>' in bandeja
    assert f'<a href="/p/{codificado}/ADR-001">ADR-001</a>' in bandeja
    estado, _, ficha = _pedir(puerto, ruta=f"/p/{codificado}")
    assert estado == 200 and f"<h1>{e}</h1>" in ficha and f'<a href="/p/{codificado}/ADR-001">' in ficha
    estado, _, pagina = _pedir(puerto, ruta=f"/p/{codificado}/ADR-001")
    assert estado == 200
    assert f'<p class="nav"><a href="/">&larr; Inbox</a> &middot; <a href="/p/{codificado}">{e}</a></p>' in pagina


@pytest.mark.parametrize("carpeta,nombre,meta", [
    ("decisions", "ADR-009-x.md", {"id": "ADR-009", "title": "Superada", "status": "superseded"}),
    ("tasks", "T-009-x.md", {"id": "T-009", "title": "Fusionada", "status": "merged"}),
    ("pending", "P-009-x.md", {"id": "P-009", "title": "Cerrado", "status": "closed"}),
    ("objectives", "OBJ-009-x.md", {"id": "OBJ-009", "title": "Logrado", "status": "achieved"})])
def test_registro_de_cada_tipo_completo_y_cerrado(sano, puerto, carpeta, nombre, meta):
    ruta = _registro(sano, carpeta, nombre, meta)
    texto = ruta.read_text(encoding="utf-8") + "palabra " * 6000 + "\n" + "x" * 3000 + "\r\nlínea final\n"
    ruta.write_bytes(texto.encode("utf-8"))
    assert len(texto) > 40000
    estado, _, cuerpo = _pedir(puerto, ruta=f"/p/sano/{meta['id']}")
    assert estado == 200
    assert f"<h1>{meta['id']} &mdash; {meta['title']}</h1>" in cuerpo
    assert f'<p class="sub">Project: sano &middot; Status: {meta["status"]}</p>' in cuerpo
    assert f"<pre>{panel_html._e(texto)}</pre>" in cuerpo
    assert cuerpo.count("palabra ") == 6000 and "\r\nlínea final\n</pre>" in cuerpo
    assert "white-space: pre-wrap; overflow-wrap: anywhere;" in cuerpo


def test_registro_se_lee_del_disco_en_cada_peticion(sano, puerto):
    assert "Tarea en revisión" in _pedir(puerto, ruta="/p/sano/T-001")[2]
    _registro(sano, "tasks", "T-001-revision.md", {"id": "T-001", "title": "Nuevo título", "status": "merged"})
    cuerpo = _pedir(puerto, ruta="/p/sano/T-001")[2]
    assert "<h1>T-001 &mdash; Nuevo título</h1>" in cuerpo and "Status: merged" in cuerpo
    _registro(sano, "tasks", "T-006-nueva.md", {"id": "T-006", "title": "Nueva", "status": "todo"})
    assert "/p/sano/T-006" in _pedir(puerto, ruta="/p/sano")[2]


def test_proyectos_con_problemas_dan_el_motivo_de_la_bandeja(con_problemas, puerto):
    for a in AVISOS_ESPERADOS:
        estado, _, cuerpo = _pedir(puerto, ruta=f"/p/{a.proyecto}")
        assert estado == 200
        assert f'<p class="avisos">This project could not be read: {panel_html._e(a.motivo)}</p>' in cuerpo
        if a.proyecto != "ilegible":
            estado, _, cuerpo = _pedir(puerto, ruta=f"/p/{a.proyecto}/ADR-001")
            assert estado == 200 and f'<p class="avisos">{panel_html._e(a.motivo)}</p>' in cuerpo
        assert "Traceback" not in cuerpo and "Internal error" not in cuerpo


def test_registro_ilegible_no_impide_abrir_los_demas(con_problemas, puerto):
    estado, _, cuerpo = _pedir(puerto, ruta="/p/ilegible/ADR-001")
    assert estado == 200 and "<h1>ADR-001 &mdash; Buena</h1>" in cuerpo and "<pre>---\nid: ADR-001" in cuerpo
    estado, _, cuerpo = _pedir(puerto, ruta="/p/ilegible/ADR-002")
    assert estado == 200
    assert ('<p class="avisos">This record is not valid UTF-8 (decisions/ADR-002-mala.md); it cannot be shown.</p>'
            in cuerpo)


def test_rutas_nuevas_con_conexion_inactiva_responden_rapido(rico, puerto):
    abiertas = _inactivas(puerto, 1)
    try:
        for ruta in ("/p/sano", "/p/sano/T-001"):
            inicio = time.perf_counter()
            assert _pedir(puerto, ruta=ruta, timeout=1)[0] == 200
            assert time.perf_counter() - inicio < 1
    finally:
        abiertas[0].close()
