"""`ratifact web`: project documents list (/d/<project>) and plain-text document page (/d/<project>/<path>),
including multi-repo `<repo>/docs/`, strict `.md`/`.txt` + exclusion rules, non-UTF-8 handling and missing code."""
from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from conftest import crear_repo
from ratifact import panel_docs, panel_html
from web_comun import (CSP, _agregar_proyecto, _memoria_v2, _pedir, _registro, con_problemas, hoy, puerto,  # noqa: F401
                       sano)


def _escribir(ruta: Path, texto: str) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    return ruta


@pytest.fixture
def con_docs(sano, entorno):
    """'sano' with a git code repo, internal docs, code docs and every kind of excluded file."""
    repo = crear_repo(entorno["base"] / "sano" / "codigo")
    _escribir(sano / "docs" / "interna.md", "# Interna\n")
    _escribir(sano / "docs" / "sub" / "nota.TXT", "nota interna\n")
    _escribir(sano / "docs" / ".oculta.md", "oculta memoria\n")
    _escribir(repo / ".gitignore", "docs/ignorado.md\ndocs/privado/\n")
    _escribir(repo / ".env", "SECRET=123\n")
    _escribir(repo / "README.md", "fuera de docs\n")
    _escribir(repo / "docs" / "guia.md", "# Guía\ncontenido\n")
    _escribir(repo / "docs" / "MAYUS.MD", "mayus\n")
    _escribir(repo / "docs" / "sub" / "plano.txt", "plano\n")
    # Exclusions (criterion 3)
    _escribir(repo / "docs" / ".env", "DOTENV=1\n")
    _escribir(repo / "docs" / ".secreto.md", "oculto\n")
    _escribir(repo / "docs" / ".oculta" / "dentro.md", "carpeta oculta\n")
    _escribir(repo / "docs" / "ignorado.md", "ignorado por git\n")
    _escribir(repo / "docs" / "privado" / "carpeta.md", "carpeta ignorada por git\n")
    _escribir(repo / "docs" / "node_modules" / "dep.md", "dependencia\n")
    _escribir(repo / "docs" / "build" / "gen.txt", "artefacto\n")
    _escribir(repo / "docs" / "esquema.sql", "SELECT 1;\n")
    _escribir(repo / "docs" / "manual.pdf", "%PDF\n")
    (repo / "docs" / "x.md").symlink_to(Path("..") / ".env")
    afuera = _escribir(entorno["tmp"] / "afuera.md", "afuera\n")
    (repo / "docs" / "externo.md").symlink_to(afuera)
    carpeta_ext = entorno["tmp"] / "enlazada"
    _escribir(carpeta_ext / "dentro.md", "carpeta enlazada\n")
    (repo / "docs" / "enlace_dir").symlink_to(carpeta_ext, target_is_directory=True)
    return {"mem": sano, "repo": repo}


def test_ficha_conserva_orden_y_agrega_documents_al_final(con_docs, puerto):
    estado, cab, cuerpo = _pedir(puerto, ruta="/p/sano")
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    secciones = ["<h2>INDEX.md</h2>", "<h2>Active objectives (0)</h2>", "<h2>Open tasks (2)</h2>",
                 "<h2>Open items (3)</h2>", "<h2>Decisions (2)</h2>", "<h2>Documents (6)</h2>"]
    posiciones = [cuerpo.index(s) for s in secciones]
    assert posiciones == sorted(posiciones)
    assert '<p><a href="/d/sano">View documents</a></p>' in cuerpo


def test_lista_agrupada_por_carpeta_en_orden_estable_y_multirepo(srv, entorno, puerto):
    raiz = entorno["base"] / "mono"
    back = crear_repo(raiz / "backend")
    front = crear_repo(raiz / "frontend")
    _escribir(back / "docs" / "api.md", "API\n")
    _escribir(back / ".gitignore", "docs/tmp.md\n")
    _escribir(back / "docs" / "tmp.md", "ignorado\n")
    _escribir(front / "docs" / "ui.txt", "UI\n")
    _escribir(raiz / "docs" / "general.md", "General\n")
    assert not srv.register_project(name="mono", path=str(raiz)).startswith("ERROR")
    mem = entorno["base"] / ".ratifact" / "mono"
    _escribir(mem / "docs" / "plan.md", "Plan\n")
    lista = panel_docs.listar("mono")
    assert lista.total == 6
    assert lista.grupos == [
        (".project/docs", [".project/docs/plan.md"]),
        ("docs", ["docs/general.md"]),
        ("backend/docs", ["backend/docs/api.md", "backend/docs/vision.md"]),
        ("frontend/docs", ["frontend/docs/ui.txt", "frontend/docs/vision.md"]),
    ]
    estado, _, cuerpo = _pedir(puerto, ruta="/d/mono")
    assert estado == 200
    assert "<h2>.project/docs (1)</h2>" in cuerpo
    assert '<li><a href="/d/mono/backend/docs/api.md">backend/docs/api.md</a></li>' in cuerpo
    assert "tmp.md" not in cuerpo
    assert cuerpo.index(".project/docs") < cuerpo.index("<h2>docs (1)</h2>") < cuerpo.index("backend/docs")


def test_lista_vacia_lo_dice(sano, puerto):
    estado, _, cuerpo = _pedir(puerto, ruta="/d/sano")
    assert estado == 200
    assert '<p class="vacio">No documents.</p>' in cuerpo


def test_exclusiones_criterio_3_todas_fuera_de_lista_y_404(con_docs, puerto):
    lista = panel_docs.listar("sano")
    rutas = [r for _, rs in lista.grupos for r in rs]
    assert rutas == [".project/docs/interna.md", ".project/docs/sub/nota.TXT",
                     "docs/MAYUS.MD", "docs/guia.md", "docs/vision.md", "docs/sub/plano.txt"]
    excluidas = [
        ".project/docs/.oculta.md", "docs/.env", "docs/.secreto.md", "docs/.oculta/dentro.md",
        "docs/ignorado.md", "docs/privado/carpeta.md", "docs/node_modules/dep.md", "docs/build/gen.txt",
        "docs/esquema.sql", "docs/manual.pdf", "docs/x.md", "docs/externo.md", "docs/enlace_dir/dentro.md",
        "README.md",
    ]
    cuerpo_lista = _pedir(puerto, ruta="/d/sano")[2]
    for ruta in excluidas:
        assert ruta not in cuerpo_lista
        assert _pedir(puerto, ruta=panel_html.url_documento("sano", ruta))[0] == 404


def test_carpeta_docs_enlazada_excluida_completa(sano, entorno, puerto):
    repo = entorno["base"] / "sano" / "codigo"
    real = entorno["tmp"] / "docs_real"
    _escribir(real / "secreto.md", "secreto\n")
    (repo / "docs").symlink_to(real, target_is_directory=True)
    (sano / "docs").symlink_to(real, target_is_directory=True)
    assert panel_docs.listar("sano").total == 0
    assert _pedir(puerto, ruta="/d/sano/docs/secreto.md")[0] == 404
    assert _pedir(puerto, ruta="/d/sano/.project/docs/secreto.md")[0] == 404


def test_documento_completo_sin_recortes_y_con_caracteres_reales(con_docs, puerto):
    nombre = "Guía (v2), Q&A final.md"
    largo = "línea de prueba " * 3000 + "\r\n<script>no</script>\r\nfin\n"
    assert len(largo) > 40000
    (con_docs["repo"] / "docs" / nombre).write_bytes(largo.encode("utf-8"))
    url = panel_html.url_documento("sano", f"docs/{nombre}")
    assert url == "/d/sano/docs/Gu%C3%ADa%20%28v2%29%2C%20Q%26A%20final.md"
    lista = _pedir(puerto, ruta="/d/sano")[2]
    assert f'<a href="{url}">docs/Guía (v2), Q&amp;A final.md</a>' in lista
    estado, _, cuerpo = _pedir(puerto, ruta=url)
    assert estado == 200
    assert ('<p class="nav"><a href="/">&larr; Inbox</a> &middot; <a href="/p/sano">sano</a> '
            '&middot; <a href="/d/sano">Documents</a></p>') in cuerpo
    assert f"<pre>{panel_html._e(largo)}</pre>" in cuerpo
    assert cuerpo.count("línea de prueba ") == 3000 and "\r\nfin\n</pre>" in cuerpo
    assert "white-space: pre-wrap; overflow-wrap: anywhere;" in cuerpo


def test_documento_no_utf8_informa_motivo_y_nombre_no_utf8_no_rompe(con_docs, puerto):
    (con_docs["repo"] / "docs" / "binario.md").write_bytes(b"hola \xff\xfe fin")
    estado, _, cuerpo = _pedir(puerto, ruta="/d/sano/docs/binario.md")
    assert estado == 200
    assert '<p class="avisos">This document is not valid UTF-8; it cannot be shown.</p>' in cuerpo
    malo = con_docs["repo"] / "docs" / os.fsdecode(b"malo-\xff.md")
    try:
        malo.write_text("texto valido\n", encoding="utf-8")
    except OSError as e:     # APFS (macOS) only accepts UTF-8 names: such a file cannot exist there
        if e.errno != errno.EILSEQ:
            raise
        pytest.skip("this filesystem rejects file names that are not valid UTF-8")
    for ruta in ("/d/sano", "/p/sano", "/search?q=guia"):
        estado, _, html = _pedir(puerto, ruta=ruta)
        assert estado == 200 and "Traceback" not in html and "Internal error" not in html


def test_sin_carpeta_de_codigo_muestra_internos_y_avisa(con_problemas, entorno, puerto):
    mem = entorno["base"] / ".ratifact" / "sin_codigo"
    _escribir(mem / "docs" / "arquitectura.md", "Solo en memoria\n")
    estado, _, cuerpo = _pedir(puerto, ruta="/d/sin_codigo")
    assert estado == 200
    assert '<p class="avisos">Code folder not found; only internal memory documents are shown.</p>' in cuerpo
    assert '<li><a href="/d/sin_codigo/.project/docs/arquitectura.md">.project/docs/arquitectura.md</a></li>' in cuerpo
    estado, _, doc = _pedir(puerto, ruta="/d/sin_codigo/.project/docs/arquitectura.md")
    assert estado == 200 and "<pre>Solo en memoria\n</pre>" in doc
