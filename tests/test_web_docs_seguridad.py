"""`ratifact web`: security of /d/ and /search — exact-list document opening (404 without echo for everything else),
XSS escaping in query input and snippets, CSP form-action 'self' with GET /search only, HTTP rules, idle connection
latency and byte-for-byte read-only check across memories and code repositories including .git."""
from __future__ import annotations

import re

import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import crear_repo
from ratifact import panel_busqueda, panel_docs, panel_html, panel_servidor
from test_web_seguridad import NO_ENCONTRADO, SIN_ACTIVO, _solo_marcado_propio
from web_comun import CSP, _commit, _foto, _inactivas, _pedir, _registro, con_problemas, hoy, puerto, sano  # noqa: F401


def _preparar(sano, entorno):
    repo = crear_repo(entorno["base"] / "sano" / "codigo")
    (repo / ".gitignore").write_text("docs/ignorado.md\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (repo / "README.md").write_text("fuera\n", encoding="utf-8")
    docs = repo / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "guia.md").write_text("Guía sana\n", encoding="utf-8")
    (docs / ".env").write_text("DOTENV=1\n", encoding="utf-8")
    (docs / "ignorado.md").write_text("ignorado\n", encoding="utf-8")
    (docs / "esquema.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (docs / "manual.pdf").write_text("%PDF\n", encoding="utf-8")
    (docs / "x.md").symlink_to(Path("..") / ".env")
    return repo


RUTAS_INVALIDAS = [
    "/d", "/d/", "/d/nadie", "/d/nadie/docs/guia.md", "/d/sano/", "/d/sano/..", "/d/..", "/d/.",
    "/d/sano/docs/..", "/d/sano/docs/%2e%2e/.env", "/d/sano/docs%2fguia.md", "/d/sano/docs%5cguia.md",
    "/d/sano/docs/guia.md%00", "/d/sano//etc/passwd", "/d/sano/%2fetc%2fpasswd", "/d/sano/README.md",
    "/d/sano/.project/schema.json", "/d/sano/docs/esquema.sql", "/d/sano/docs/manual.pdf", "/d/sano/docs/.env",
    "/d/sano/docs/x.md", "/d/sano/docs/ignorado.md", "/d/sano/docs/GUIA.MD", "/d/sano/%ff", "/d/sano/%2",
    "/d/%3Cscript%3Eeco%3C%2Fscript%3E/docs/guia.md", "/search/extra",
]


def test_rutas_doc_invalidas_o_excluidas_404_sin_datos_ni_eco(sano, entorno, puerto):
    _preparar(sano, entorno)
    for ruta in RUTAS_INVALIDAS:
        estado, cab, cuerpo = _pedir(puerto, ruta=ruta)
        assert estado == 404, ruta
        assert cuerpo == NO_ENCONTRADO, ruta
        assert cab["content-security-policy"] == [CSP], ruta
        visible = re.sub(r"<style>.*?</style>", "", cuerpo, flags=re.S)      # the stylesheet says "text-decoration"
        assert "SECRET" not in cuerpo and "DOTENV" not in cuerpo and "eco" not in visible, ruta


def test_documento_solo_abre_coincidencia_exacta_en_lista(sano, entorno):
    _preparar(sano, entorno)
    assert panel_docs.documento("sano", "docs/guia.md").texto == "Guía sana\n"
    for mala in ("../.env", "docs/../.env", "/etc/passwd", "README.md", "docs/x.md", "docs/.env",
                 "docs/ignorado.md", "docs/esquema.sql", "docs/manual.pdf", ".project/schema.json"):
        assert panel_docs.documento("sano", mala) is None


def test_xss_en_consulta_value_y_fragmentos_escapado_y_csp(sano, entorno, puerto):
    repo = _preparar(sano, entorno)
    payload = '"><script>alert(1)</script>'
    (repo / "docs" / "xss.md").write_text(f"Antes {payload} </pre><b>fuera</b>\n", encoding="utf-8")
    estado, cab, cuerpo = _pedir(puerto, ruta="/search?q=" + quote(payload, safe=""))
    assert estado == 200
    assert cab["content-security-policy"] == [CSP]
    assert "form-action 'self'" in cab["content-security-policy"][0]
    escapado = panel_html._e(payload)
    assert f'<input type="search" name="q" value="{escapado}"' in cuerpo
    assert f"Antes {escapado} &lt;/pre&gt;&lt;b&gt;fuera&lt;/b&gt;" in cuerpo
    assert "<script" not in cuerpo and "<b>fuera</b>" not in cuerpo
    _solo_marcado_propio(cuerpo)
    assert not SIN_ACTIVO.search(cuerpo)


def test_rutas_nuevas_solo_get_y_head(sano, entorno, puerto):
    _preparar(sano, entorno)
    for ruta in ("/d/sano", "/d/sano/docs/guia.md", "/search", "/search?q=guia"):
        for metodo in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            estado, cab, cuerpo = _pedir(puerto, metodo, ruta=ruta)
            assert estado == 405 and cab["allow"] == ["GET, HEAD"] and "Guía sana" not in cuerpo, (ruta, metodo)


@pytest.mark.parametrize("ruta", ["/d/sano", "/d/sano/docs/guia.md", "/search", "/search?q=guia"])
def test_rutas_nuevas_host_cors_html_y_conexion_inactiva(sano, entorno, puerto, ruta):
    _preparar(sano, entorno)
    estado, cab, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    assert cab["content-type"] == ["text/html; charset=utf-8"]
    assert not [k for k in cab if k.startswith("access-control-")]
    assert not SIN_ACTIVO.search(cuerpo)
    _solo_marcado_propio(cuerpo)
    estado, _, head = _pedir(puerto, "HEAD", ruta=ruta)
    assert estado == 200 and head == ""
    for host in ("evil.example", f"127.0.0.1:{puerto}.evil.example"):
        estado, cab, body = _pedir(puerto, ruta=ruta, host=host)
        assert estado == 403 and "sano" not in body and "Guía" not in body
        assert not [k for k in cab if k.startswith("access-control-")]
    abiertas = _inactivas(puerto, 1)
    try:
        inicio = time.perf_counter()
        assert _pedir(puerto, ruta=ruta, timeout=1)[0] == 200
        assert time.perf_counter() - inicio < 1
    finally:
        abiertas[0].close()


@pytest.mark.parametrize("ruta,modulo,funcion", [
    ("/d/sano", panel_docs, "listar"),
    ("/d/sano/docs/guia.md", panel_docs, "documento"),
    ("/search?q=guia", panel_busqueda, "buscar"),
])
def test_rutas_nuevas_500_sin_traceback(sano, entorno, puerto, monkeypatch, ruta, modulo, funcion):
    _preparar(sano, entorno)

    def falla(*a, **k):
        raise RuntimeError("secreto interno")
    monkeypatch.setattr(modulo, funcion, falla)
    estado, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 500 and cuerpo == panel_html.error(500, "Internal error while reading the memories.")
    assert "Traceback" not in cuerpo and "secreto" not in cuerpo


def test_rutas_nuevas_no_escriben_ni_en_memorias_ni_en_repos_con_git(con_problemas, entorno, monkeypatch):
    """Byte-for-byte snapshot of every memory AND every code repo (including both .git folders) stays identical."""
    monkeypatch.setenv("XDG_STATE_HOME", str(entorno["tmp"] / "state"))
    repo = _preparar(entorno["base"] / ".ratifact" / "sano", entorno)
    _commit(repo, "2026-12-10T12:00:00+00:00", "docs iniciales")
    _commit(entorno["base"] / ".ratifact" / "sano", "2026-12-10T12:00:00+00:00", "memoria inicial")
    antes = _foto(entorno["tmp"])
    assert any(k.startswith("Projects/sano/codigo/.git/") for k in antes)
    assert any(k.startswith("Projects/.ratifact/sano/.git/") for k in antes)
    assert any(k.startswith("Projects/.ratifact/viejo/.git/") for k in antes)
    s = panel_servidor.crear_servidor(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    p = s.server_address[1]
    try:
        rutas = [
            "/", "/p/sano", "/d/sano", "/d/sano/docs/guia.md", "/d/sano/docs/x.md", "/d/sano/docs/.env",
            "/d/sin_codigo", "/d/viejo", "/d/nadie", "/search", "/search?q=guia", "/search?q=T-001",
            "/search?q=no_existe", "/search?q=%ff",
        ]
        for r in rutas:
            for m in ("GET", "HEAD", "POST"):
                _pedir(p, m, ruta=r)
    finally:
        s.shutdown()
        s.server_close()
    assert _foto(entorno["tmp"]) == antes
