"""`ratifact web` sidebar: on every data page, never on error pages, counts that match the inbox rows, projects that
could not be read, a sidebar that fails without taking the page down, escaping, and one read per project."""
from __future__ import annotations

import re
from collections import Counter

import pytest

from ratifact import catalogo, panel_barra, panel_datos, panel_servidor
from web_comun import (AVISOS_ESPERADOS, _agregar_proyecto, _memoria_v2, _pedir, _registro, con_problemas,  # noqa: F401
                       hoy, puerto, sano)
from test_web_seguridad import _solo_marcado_propio

NAV = '<nav class="barra" aria-label="Project navigation">'
PAGINAS = ["/", "/tasks", "/tasks?project=sano", "/flow", "/flow?days=7", "/p/sano", "/p/sano/T-001", "/d/sano",
           "/search?q=sano"]


@pytest.fixture
def varios(sano, entorno):
    """'sano' plus 'zeta' (one proposed decision) and 'otro' (nothing waits for the user)."""
    zeta = _memoria_v2(entorno["base"] / ".ratifact" / "zeta")
    _registro(zeta, "decisions", "ADR-001-z.md", {"id": "ADR-001", "title": "Z", "status": "proposed"})
    _agregar_proyecto(entorno, "zeta", entorno["base"] / "no-existe", zeta)
    otro = _memoria_v2(entorno["base"] / ".ratifact" / "otro")
    _registro(otro, "decisions", "ADR-001-o.md", {"id": "ADR-001", "title": "O", "status": "accepted"})
    _agregar_proyecto(entorno, "otro", entorno["base"] / "no-existe", otro)


def _barra(cuerpo: str) -> str:
    return re.search(r"<nav .*?</nav>", cuerpo, re.S).group(0)


def _item(barra: str, nombre: str) -> str:
    return re.search(rf"<li><a href=\"/p/{nombre}\"[^>]*>{nombre}</a>(.*?)</li>", barra, re.S).group(0)


@pytest.mark.parametrize("ruta", PAGINAS)
def test_barra_en_todas_las_paginas_con_datos(varios, puerto, ruta):
    estado, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 200 and cuerpo.count(NAV) == 1 and cuerpo.count("<nav") == 1
    barra = _barra(cuerpo)
    assert re.findall(r'<a href="([^"]*)"', barra) == ["/", "/tasks", "/flow", "/p/otro", "/p/sano", "/p/zeta"]
    assert re.search(r'<a href="/tasks"[^>]*>Open tasks</a><span class="cuenta">2<span class="oculto"> open tasks'
                     r'</span></span>', barra)


def test_barra_marca_la_pagina_o_el_proyecto_actual(varios, puerto):
    def marcadas(ruta):
        return re.findall(r'<a href="([^"]*)" aria-current="(\w+)"', _barra(_pedir(puerto, ruta=ruta)[2]))
    assert marcadas("/") == [("/", "page")]
    assert marcadas("/tasks") == [("/tasks", "page")]
    assert marcadas("/tasks?project=sano") == [("/tasks", "page")]
    assert marcadas("/flow") == [("/flow", "page")]
    assert marcadas("/flow?days=7") == [("/flow", "page")]
    assert marcadas("/p/sano") == [("/p/sano", "page")]
    assert marcadas("/p/sano/T-001") == [("/p/sano", "true")]
    assert marcadas("/d/sano") == [("/p/sano", "true")]
    assert marcadas("/search?q=sano") == []


def test_numero_de_cada_proyecto_coincide_con_la_bandeja(varios, con_problemas, hoy):
    lectura = panel_datos.leer_todo()
    b = panel_datos.bandeja(hoy, lectura)
    filas = Counter(f.proyecto for g in (b.decisiones, b.tareas, b.pendientes) for f in g)
    cuentas = panel_barra.cuentas(lectura, hoy)
    assert {n: c for n, c in cuentas.items() if c is not None} == {n: filas.get(n, 0) for n in lectura.datos}
    assert cuentas["sano"] == 3 and cuentas["zeta"] == 1 and cuentas["otro"] == 0 and cuentas["sin_codigo"] == 1


def test_numero_en_la_pagina_con_texto_accesible_y_cero_sin_numero(varios, puerto):
    barra = _barra(_pedir(puerto)[2])
    assert _item(barra, "sano") == ('<li><a href="/p/sano">sano</a><span class="cuenta">3<span class="oculto"> '
                                    'items waiting for you</span></span></li>')
    assert ('<span class="cuenta">1<span class="oculto"> item waiting for you</span></span>'
            in _item(barra, "zeta"))
    assert _item(barra, "otro") == '<li><a href="/p/otro">otro</a></li>'


def test_proyecto_que_no_se_pudo_leer_dice_not_read(con_problemas, puerto):
    barra = _barra(_pedir(puerto, ruta="/p/sano")[2])
    for aviso in AVISOS_ESPERADOS:
        assert _item(barra, aviso.proyecto).endswith('<span class="noleido">not read</span></li>')
    assert "not read" not in _item(barra, "sano")
    assert barra.count("not read") == len(AVISOS_ESPERADOS)


def test_si_falla_la_barra_la_pagina_abre_igual(varios, puerto, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(panel_barra, "cuentas", falla)
    for ruta in PAGINAS:
        estado, _, cuerpo = _pedir(puerto, ruta=ruta)
        assert estado == 200, ruta
        barra = _barra(cuerpo)
        assert "The project list is not available." in barra and "/p/zeta" not in barra and "boom" not in cuerpo
    assert "<h2>Proposed decisions (2)</h2>" in _pedir(puerto)[2]
    assert "<h1>sano</h1>" in _pedir(puerto, ruta="/p/sano")[2]


def test_si_falla_la_lectura_de_la_barra_las_paginas_se_leen_solas(varios, puerto, monkeypatch):
    llamadas = []
    original = panel_datos.leer_todo

    def falla():
        llamadas.append(1)
        raise OSError("disco")
    monkeypatch.setattr(panel_servidor.panel_datos, "leer_todo", falla)
    for ruta in ("/p/sano", "/p/sano/T-001", "/d/sano", "/tasks"):
        estado, _, cuerpo = _pedir(puerto, ruta=ruta)
        assert estado == 200 and "The project list is not available." in cuerpo, ruta
    assert "<h1>sano</h1>" in _pedir(puerto, ruta="/p/sano")[2] and llamadas
    monkeypatch.setattr(panel_servidor.panel_datos, "leer_todo", original)


def test_respuestas_de_error_sin_barra_ni_nombres_de_proyecto(varios, puerto, monkeypatch):
    llamadas = []
    original = panel_datos.leer_todo
    monkeypatch.setattr(panel_servidor.panel_datos, "leer_todo", lambda: llamadas.append(1) or original())
    respuestas = [_pedir(puerto, host="evil.example:80"), _pedir(puerto, host=None),
                  _pedir(puerto, ruta="/nada"), _pedir(puerto, metodo="POST"), _pedir(puerto, metodo="DELETE", ruta="/p/sano")]
    monkeypatch.setattr(panel_servidor, "_despachar", lambda ruta: 1 / 0)
    respuestas.append(_pedir(puerto))
    assert [r[0] for r in respuestas] == [403, 403, 404, 405, 405, 500]
    for _, _, cuerpo in respuestas:
        assert "<nav" not in cuerpo and "class=\"marco" not in cuerpo
        assert not any(n in cuerpo for n in ("sano", "zeta", "otro"))
    assert llamadas == []


def test_nombres_de_proyecto_escapados_en_la_barra(varios, entorno, puerto):
    mem = _memoria_v2(entorno["base"] / ".ratifact" / "raro")
    _agregar_proyecto(entorno, '<b>"x"&', entorno["base"] / "no-existe", mem)
    cuerpo = _pedir(puerto)[2]
    assert '<a href="/p/%3Cb%3E%22x%22%26">&lt;b&gt;&quot;x&quot;&amp;</a>' in _barra(cuerpo)
    assert "<b>" not in cuerpo
    _solo_marcado_propio(cuerpo)


def test_cada_proyecto_se_lee_una_vez_por_peticion(varios, puerto, monkeypatch):
    lecturas = []
    original = catalogo._registros_de
    monkeypatch.setattr(catalogo, "_registros_de", lambda mem, p: lecturas.append((str(mem), p)) or original(mem, p))
    for ruta in ("/", "/tasks", "/tasks?project=sano", "/flow", "/p/sano", "/p/sano/T-001", "/p/sano/ADR-001",
                 "/d/sano"):
        lecturas.clear()
        _pedir(puerto, ruta=ruta)
        assert lecturas and set(Counter(lecturas).values()) == {1}, (ruta, Counter(lecturas))
        assert len(lecturas) == 3 * 4, ruta       # three projects, four kinds of record each


def test_la_barra_no_calcula_desde_cuando(varios, puerto, monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError("waiting since is not needed here")
    monkeypatch.setattr(panel_datos, "desde_estado", prohibido)
    for ruta in ("/p/sano", "/p/sano/T-001", "/d/sano", "/search?q=sano"):
        cuerpo = _pedir(puerto, ruta=ruta)[2]
        assert 'items waiting for you' in _barra(cuerpo), ruta
