"""`ratifact web` project and record pages: only INDEX.md and records the catalog lists are opened, looked up by
registered project and exact id (nothing in a URL is a file path); links out of the memory are not followed; every
text is escaped and the only links are internal; the inbox's HTTP rules hold on the new routes."""
from __future__ import annotations

import re

import pytest

from ratifact import panel_ficha, panel_html, panel_servidor
from web_comun import CSP, _agregar_proyecto, _memoria_v2, _pedir, _registro, hoy, puerto, sano  # noqa: F401

NO_ENCONTRADO = panel_html.error(404, "Not found.")
SIN_ACTIVO = re.compile(
    r"<script|<link|<img|<iframe|\bsrc=|\bhref=(?!\"(?:/(?!/)|#[a-z0-9-]+\"))|https?://|@import|url\(|\bon\w+=")
ETIQUETAS = {"html", "head", "meta", "title", "style", "body", "h1", "h2", "p", "a", "pre", "table", "tr", "th", "td",
             "ul", "li", "strong", "div", "form", "input", "button", "!DOCTYPE", "nav", "main", "section", "span"}
ATRIBUTOS = {"lang", "charset", "class", "id", "href", "method", "action", "type", "name", "value", "placeholder",
             "content", "aria-current", "aria-label"}


def _solo_marcado_propio(cuerpo: str) -> None:
    """Every tag is one the pages write, with only their attributes, every link is internal, and any form is GET /search."""
    for nombre, atributos in re.findall(r"</?(!?[A-Za-z][A-Za-z0-9]*)([^>]*)>", cuerpo):
        assert nombre in ETIQUETAS, nombre
        assert set(re.findall(r"([\w-]+)=", re.sub(r'"[^"]*"', '""', atributos))) <= ATRIBUTOS, atributos
        if nombre == "form" and atributos.strip():
            assert 'method="get"' in atributos and 'action="/search"' in atributos, atributos
    hrefs = re.findall(r'href="([^"]*)"', cuerpo)
    assert hrefs and all((h.startswith("/") and not h.startswith("//")) or re.fullmatch(r"#[a-z0-9-]+", h)
                         for h in hrefs)


@pytest.mark.parametrize("ruta", [
    "/p/nadie", "/p/nadie/T-001", "/p/sano/T-999", "/p/sano/OBJ-001", "/p/sano/t-001", "/p/sano/T-1",
    "/p/sano/T-001-revision", "/p/sano/T-001.md", "/p/..", "/p/sano/..", "/p/.", "/p/%2e%2e", "/p/%2e%2e%2f",
    "/p/%2e%2e%2fsano", "/p/sano/%2e%2e%2fschema.json", "/p/sano%2ftasks", "/p/sano/tasks%2fT-001-revision.md",
    "/p/sano/%00", "/p/sano%00", "/p/sano/T-001%00", "/p/%ff", "/p/sano/%c3%28", "/p/sano/%zz", "/p/sano/%2",
    "/p//etc/passwd", "/p/sano//etc/passwd", "/p/%2fetc%2fpasswd", "/p/sano/%2fetc%2fpasswd", "/p/sano/schema.json",
    "/p/sano/INDEX.md", "/p/sano/T-001/extra", "/p/sano/", "/p/", "/p", "/p/sano%5cT-001", "/schema.json",
    "/p/sano/T-001/..", "/P/sano", "/p/SANO"])
def test_rutas_invalidas_404_sin_datos(sano, puerto, ruta):
    estado, cab, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 404
    assert cuerpo == NO_ENCONTRADO
    assert cab["content-security-policy"] == [CSP]


@pytest.mark.parametrize("ruta,esperado", [
    ("/", ()), ("/?x=1", ()), ("/p/sano", ("sano",)), ("/p/sano/T-001", ("sano", "T-001")),
    ("/p/a%20b%26c%3C", ("a b&c<",)), ("/p/acentuaci%C3%B3n", ("acentuación",)),
    ("/p/..", None), ("/p/.", None), ("/p/%2e%2e", None), ("/p/%2E", None), ("/p/%2e%2e%2f", None),
    ("/p/a%2fb", None), ("/p/a%5cb", None), ("/p/a%00", None), ("/p/%ff", None), ("/p/%c3%28", None),
    ("/p/%zz", None), ("/p/a%2", None), ("/p//etc", None), ("/p/a/", None), ("/p/a/b/c", None), ("/x/a", None),
    ("http://127.0.0.1/p/a", None), ("/etc/passwd", None)])
def test_ruta_se_decodifica_por_segmento(ruta, esperado):
    assert panel_servidor._ruta(ruta) == esperado


@pytest.mark.parametrize("nombre,ruta", [("..", "/p/%2e%2e"), ("a/b", "/p/a%2fb"), ("a\\b", "/p/a%5cb"),
                                         (".", "/p/."), ("a\x00", "/p/a%00")])
def test_nombre_registrado_peligroso_no_se_abre_por_url(entorno, srv, puerto, nombre, ruta):
    mem = _memoria_v2(entorno["base"] / ".ratifact" / "peligro")
    _registro(mem, "decisions", "ADR-001-x.md", {"id": "ADR-001", "title": "X", "status": "proposed"})
    _agregar_proyecto(entorno, nombre, entorno["base"] / "no-existe", mem)
    assert panel_ficha.ficha(nombre) is not None       # the name exists, but its URL is refused
    for r in (ruta, ruta + "/ADR-001"):
        estado, _, cuerpo = _pedir(puerto, ruta=r)
        assert estado == 404 and cuerpo == NO_ENCONTRADO


def test_el_texto_pedido_no_se_repite(sano, puerto):
    estado, _, cuerpo = _pedir(puerto, ruta="/p/%3Cscript%3Eeco%3C%2Fscript%3E/T-001")
    assert estado == 404 and cuerpo == NO_ENCONTRADO and "eco" not in re.sub(r"<style>.*?</style>", "", cuerpo, flags=re.S)


def test_solo_registros_del_catalogo(sano):
    """A file next to the records that the catalog does not list is never opened, whatever the id looks like."""
    (sano / "tasks" / "notas.md").write_text("secreto", encoding="utf-8")
    (sano / "tasks" / "T-xyz.md").write_text("secreto", encoding="utf-8")
    assert panel_ficha.registro("sano", "T-001").texto.startswith("---\nid: T-001\n")
    for id_ in ("notas", "T-xyz", "T-001-revision", "../schema.json", "T-001/../../schema.json", "/etc/passwd"):
        assert panel_ficha.registro("sano", id_) is None
    assert panel_ficha.ficha("../sano") is None and panel_ficha.registro("../sano", "T-001") is None


def test_registro_enlace_fuera_de_la_memoria_404(sano, entorno, puerto):
    afuera = entorno["tmp"] / "afuera.md"
    afuera.write_text("---\nid: T-007\ntitle: Secreto de afuera\nstatus: todo\n---\nsecreto\n", encoding="utf-8")
    (sano / "tasks" / "T-007-enlace.md").symlink_to(afuera)
    estado, _, cuerpo = _pedir(puerto, ruta="/p/sano/T-007")
    assert estado == 404 and cuerpo == NO_ENCONTRADO
    ficha = _pedir(puerto, ruta="/p/sano")[2]
    assert "T-007" not in ficha and "Secreto" not in ficha
    assert "Secreto" not in _pedir(puerto)[2]


def test_carpeta_enlazada_fuera_de_la_memoria_404(sano, entorno, puerto):
    afuera = entorno["tmp"] / "afuera"
    afuera.mkdir()
    (afuera / "OBJ-001-x.md").write_text("---\nid: OBJ-001\ntitle: Secreto\nstatus: active\n---\n", encoding="utf-8")
    (sano / "objectives").symlink_to(afuera, target_is_directory=True)
    assert _pedir(puerto, ruta="/p/sano/OBJ-001")[0] == 404
    assert "Secreto" not in _pedir(puerto, ruta="/p/sano")[2]


def test_index_enlace_fuera_de_la_memoria_aviso(sano, entorno, puerto):
    afuera = entorno["tmp"] / "INDEX.md"
    afuera.write_text("secreto de afuera\n", encoding="utf-8")
    (sano / "INDEX.md").unlink()
    (sano / "INDEX.md").symlink_to(afuera)
    estado, _, cuerpo = _pedir(puerto, ruta="/p/sano")
    assert estado == 200
    assert ('<h2>INDEX.md</h2>\n<p class="vacio">INDEX.md is a link pointing outside the memory; it is not shown.</p>'
            in cuerpo)
    assert "secreto" not in cuerpo


def test_enlace_dentro_de_la_memoria_se_muestra(sano, puerto):
    (sano / "notas-index.md").write_text("indice real\n", encoding="utf-8")
    (sano / "INDEX.md").unlink()
    (sano / "INDEX.md").symlink_to(sano / "notas-index.md")
    assert "<pre>indice real\n</pre>" in _pedir(puerto, ruta="/p/sano")[2]


PELIGROSO = ("<script>alert(1)</script>\n</pre><b>fuera</b>\n<img src=x onerror=alert(1)>\n"
             "[clic](javascript:alert(1)) <a href=\"javascript:alert(2)\">a</a> <a href=//evil.example>b</a>\n"
             "```html\n<style>body{}</style>\n```\n")
ESCAPADO = ("&lt;script&gt;alert(1)&lt;/script&gt;\n&lt;/pre&gt;&lt;b&gt;fuera&lt;/b&gt;\n"
            "&lt;img src=x onerror=alert(1)&gt;\n[clic](javascript:alert(1)) "
            "&lt;a href=&quot;javascript:alert(2)&quot;&gt;a&lt;/a&gt; &lt;a href=//evil.example&gt;b&lt;/a&gt;\n"
            "```html\n&lt;style&gt;body{}&lt;/style&gt;\n```\n")


def test_contenido_se_escapa_completo(sano, puerto):
    ruta = _registro(sano, "decisions", "ADR-005-xss.md",
                     {"id": "ADR-005", "title": "<img src=x onerror=alert(1)>", "status": "proposed"})
    ruta.write_text(ruta.read_text(encoding="utf-8") + PELIGROSO, encoding="utf-8")
    (sano / "INDEX.md").write_text(PELIGROSO, encoding="utf-8")
    registro = _pedir(puerto, ruta="/p/sano/ADR-005")[2]
    assert f"{ESCAPADO}</pre>" in registro
    assert "<h1>ADR-005 &mdash; &lt;img src=x onerror=alert(1)&gt;</h1>" in registro
    ficha = _pedir(puerto, ruta="/p/sano")[2]
    assert f"<pre>{ESCAPADO}</pre>" in ficha
    for cuerpo in (registro, ficha, _pedir(puerto)[2]):
        _solo_marcado_propio(cuerpo)
        assert cuerpo.count("<pre>") == cuerpo.count("</pre>") <= 1
        assert "<script" not in cuerpo and "<img" not in cuerpo and "<style>body" not in cuerpo


def test_enlace_solo_acepta_rutas_internas():
    assert panel_html.enlace("/p/x", "<x>") == '<a href="/p/x">&lt;x&gt;</a>'
    for malo in ("javascript:alert(1)", "//evil.example/", "https://evil.example/", "p/x", ""):
        with pytest.raises(ValueError):
            panel_html.enlace(malo, "x")


@pytest.mark.parametrize("ruta", ["/p/sano", "/p/sano/T-001"])
@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_rutas_nuevas_solo_get_y_head(sano, puerto, ruta, metodo):
    estado, cab, cuerpo = _pedir(puerto, metodo, ruta=ruta)
    assert estado == 405 and cab["allow"] == ["GET, HEAD"] and "Tarea" not in cuerpo


@pytest.mark.parametrize("ruta", ["/p/sano", "/p/sano/T-001"])
def test_rutas_nuevas_reglas_http(sano, puerto, ruta):
    estado, cab, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    assert cab["content-type"] == ["text/html; charset=utf-8"]
    assert not [k for k in cab if k.startswith("access-control-")]
    assert not SIN_ACTIVO.search(cuerpo)
    _solo_marcado_propio(cuerpo)
    estado, _, cuerpo = _pedir(puerto, "HEAD", ruta=ruta)
    assert estado == 200 and cuerpo == ""
    for host in ("evil.example", f"127.0.0.1:{puerto}.evil.example"):
        estado, cab, cuerpo = _pedir(puerto, ruta=ruta, host=host)
        assert estado == 403 and "Tarea" not in cuerpo and "sano" not in cuerpo
        assert not [k for k in cab if k.startswith("access-control-")]


@pytest.mark.parametrize("ruta,funcion", [("/p/sano", "ficha"), ("/p/sano/T-001", "registro")])
def test_rutas_nuevas_error_interno_sin_traceback(sano, puerto, monkeypatch, ruta, funcion):
    def falla(*a, **k):
        raise RuntimeError("secreto interno")
    monkeypatch.setattr(panel_ficha, funcion, falla)
    estado, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 500 and cuerpo == panel_html.error(500, "Internal error while reading the memories.")
