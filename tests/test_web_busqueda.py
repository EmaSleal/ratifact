"""`ratifact web`: cross-project GET /search across records of every status, INDEX.md and allowed documents:
accent/case-insensitive literal phrase, ranking, 20-per-project cap, input validation and incomplete-search warnings."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import crear_repo
from ratifact import config, panel_busqueda
from web_comun import (AVISOS_ESPERADOS, CSP, _agregar_proyecto, _memoria_v2, _pedir, _registro, con_problemas,  # noqa: F401
                       hoy, puerto, sano)


def _escribir(ruta: Path, texto: str) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    return ruta


@pytest.fixture
def dos_proyectos(srv, entorno):
    """Two projects ('alfa', 'beta') with records in closed/open states, INDEX.md and docs."""
    r1 = crear_repo(entorno["base"] / "alfa")
    r2 = crear_repo(entorno["base"] / "beta")
    assert not srv.register_project(name="alfa", path=str(r1)).startswith("ERROR")
    assert not srv.register_project(name="beta", path=str(r2)).startswith("ERROR")
    m1 = entorno["base"] / ".ratifact" / "alfa"
    m2 = entorno["base"] / ".ratifact" / "beta"
    _escribir(m1 / "INDEX.md", "# Alfa\nResumen de Facturación electrónica y 100% real.\n")
    _escribir(m2 / "INDEX.md", "# Beta\nOtro proyecto con FACTURACION anual.\n")
    _registro(m1, "tasks", "T-051-cierre.md", {"id": "T-051", "title": "Panel de lectura", "status": "merged"})
    t52 = _registro(m1, "tasks", "T-052-ref.md", {"id": "T-052", "title": "Sigue a T-051", "status": "discarded"})
    t52.write_text(t52.read_text(encoding="utf-8") + "Ver detalle de T-051 en el cuerpo.\n", encoding="utf-8")
    _registro(m1, "decisions", "ADR-010-fact.md", {"id": "ADR-010", "title": "Cierre de facturación",
                                                   "status": "superseded"})
    _registro(m1, "pending", "P-009-cerrado.md", {"id": "P-009", "title": "Tema", "status": "closed"})
    _registro(m1, "objectives", "OBJ-003-logrado.md", {"id": "OBJ-003", "title": "Meta", "status": "achieved"})
    _escribir(m1 / "docs" / "interna.md", "Mención a T-051 y Facturacio\u0301n (NFD).\n")
    _escribir(r1 / "docs" / "facturacion-manual.md", "Solo texto general.\n")
    _escribir(r1 / "docs" / "simbolos.txt", "Patrón literal a.b*c(d)%e aquí.\nNo coincide axbccc(d)%e.\n")
    _escribir(r1 / "src" / "codigo.py", "facturacion en codigo fuente\n")
    _escribir(r1 / "docs" / ".env", "facturacion oculta\n")
    _escribir(r1 / ".gitignore", "docs/ignorado.md\n")
    _escribir(r1 / "docs" / "ignorado.md", "facturacion ignorada\n")
    _escribir(r2 / "docs" / "nota.md", "Aquí habla de facturación también.\n")
    return {"m1": m1, "r1": r1, "m2": m2, "r2": r2}


def test_bandeja_y_busqueda_tienen_formulario_get(dos_proyectos, puerto):
    esperado = '<form class="buscar" method="get" action="/search">'
    for ruta in ("/", "/search", "/search?q=facturacion"):
        estado, cab, cuerpo = _pedir(puerto, ruta=ruta)
        assert estado == 200 and cab["content-security-policy"] == [CSP]
        assert esperado in cuerpo and '<input type="search" name="q"' in cuerpo
        assert "<script" not in cuerpo


def test_busqueda_frase_literal_sin_acentos_ni_mayusculas_y_simbolos(dos_proyectos, puerto):
    for q in ("facturacion", "facturación", "FACTURACIÓN"):
        res = panel_busqueda.buscar(q)
        rutas = {g.proyecto: [f.id_o_ruta for f in g.filas] for g in res.grupos}
        assert rutas == {
            "alfa": ["ADR-010", "docs/facturacion-manual.md", "INDEX.md", ".project/docs/interna.md"],
            "beta": ["INDEX.md", "docs/nota.md"],
        }
    assert "codigo.py" not in _pedir(puerto, ruta="/search?q=facturacion")[2]
    assert "ignorado.md" not in _pedir(puerto, ruta="/search?q=facturacion")[2]
    assert ".env" not in _pedir(puerto, ruta="/search?q=facturacion")[2]
    # Literal symbols: '.', '*', '(', '%'
    res_sim = panel_busqueda.buscar("a.b*c(d)%e")
    assert [f.id_o_ruta for g in res_sim.grupos for f in g.filas] == ["docs/simbolos.txt"]
    assert panel_busqueda.buscar("axb*c(d)%e").grupos == []


def test_reconoce_ids_y_ordena_id_exacto_titulo_y_contenido(dos_proyectos, puerto):
    for q in ("t-51", "T-051"):
        res = panel_busqueda.buscar(q)
        assert len(res.grupos) == 1 and res.grupos[0].proyecto == "alfa"
        filas = res.grupos[0].filas
        assert [(f.id_o_ruta, f.prioridad) for f in filas] == [
            ("T-051", 0),
            ("T-052", 1),
            (".project/docs/interna.md", 2),
        ]
    estado, _, cuerpo = _pedir(puerto, ruta="/search?q=t-51")
    assert estado == 200
    assert ('<tr><td><a href="/p/alfa">alfa</a></td><td class="id"><a href="/p/alfa/T-051">T-051</a></td>'
            '<td>Panel de lectura</td><td>merged</td>') in cuerpo
    assert cuerpo.index("/p/alfa/T-051") < cuerpo.index("/p/alfa/T-052") < cuerpo.index("/d/alfa/.project/docs/interna.md")
    # INDEX links to project page
    cuerpo_idx = _pedir(puerto, ruta="/search?q=FACTURACION")[2]
    assert '<td class="id"><a href="/p/beta">INDEX.md</a></td><td></td><td></td>' in cuerpo_idx


def test_una_fila_por_archivo_y_fragmento_200_caracteres_incluye_coincidencia(dos_proyectos):
    larga = ("a" * 300) + " PALABRA_CLAVE " + ("b" * 300) + "\nPALABRA_CLAVE segunda línea\n"
    _escribir(dos_proyectos["r1"] / "docs" / "larga.md", larga)
    res = panel_busqueda.buscar("palabra_clave")
    filas = res.grupos[0].filas
    assert len(filas) == 1 and filas[0].id_o_ruta == "docs/larga.md"
    assert len(filas[0].fragmento) <= 200
    assert "PALABRA_CLAVE" in filas[0].fragmento


def test_tope_20_por_proyecto_no_oculta_otros_proyectos(dos_proyectos, puerto):
    for i in range(25):
        _escribir(dos_proyectos["r1"] / "docs" / f"doc-{i:02d}.md", f"coincide_mucho {i}\n")
    _escribir(dos_proyectos["r2"] / "docs" / "unico.md", "coincide_mucho en beta\n")
    res = panel_busqueda.buscar("coincide_mucho")
    assert [(g.proyecto, len(g.filas), g.total, g.omitidos) for g in res.grupos] == [
        ("alfa", 20, 25, 5),
        ("beta", 1, 1, 0),
    ]
    cuerpo = _pedir(puerto, ruta="/search?q=coincide_mucho")[2]
    assert "5 more matches omitted in alfa." in cuerpo
    assert 'href="/d/beta/docs/unico.md"' in cuerpo


@pytest.mark.parametrize("ruta,mensaje", [
    ("/search", "Enter at least 2 characters to search."),
    ("/search?x=1", "Enter at least 2 characters to search."),
    ("/search?q=", "Enter at least 2 characters to search."),
    ("/search?q=%20%20", "Enter at least 2 characters to search."),
    ("/search?q=a", "Enter at least 2 characters to search."),
    ("/search?q=" + "x" * 201, "Query is too long (maximum 200 characters)."),
    ("/search?q=%ff", "The search query is not valid UTF-8."),
    ("/search?q=%c3%28", "The search query is not valid UTF-8."),
    ("/search?q=a%00b", "Invalid search query."),
])
def test_validacion_de_entrada_no_busca_ni_falla(dos_proyectos, puerto, monkeypatch, ruta, mensaje):
    monkeypatch.setattr(panel_busqueda, "_buscar_proyecto", lambda *a, **k: pytest.fail("must not search"))
    estado, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 200 and f'<p class="avisos">{mensaje}</p>' in cuerpo and "Traceback" not in cuerpo


@pytest.mark.parametrize("ruta", ["/search?q=nota&q=otra", "/search?q=100%25", "/search?q=%zz", "/search?q=a%2",
                                  "/search?===&&&"])
def test_parametros_raros_sin_error_interno(dos_proyectos, puerto, ruta):
    estado, _, cuerpo = _pedir(puerto, ruta=ruta)
    assert estado == 200 and "Traceback" not in cuerpo and "Internal error" not in cuerpo


def test_avisos_proyectos_incompletos_omitidos_y_no_matches(con_problemas, entorno, puerto, monkeypatch):
    # Add an oversized doc and an unreadable doc in 'sano'
    repo_sano = entorno["base"] / "sano" / "codigo"
    _escribir(repo_sano / "docs" / "grande.md", "grande " * 60)
    (repo_sano / "docs" / "roto.md").write_bytes(b"\xff\xfe")
    monkeypatch.setattr(config, "LIMITE_ARCHIVO_BUSQUEDA", 250)
    # No matches must STILL show every warning and skipped counts
    estado, _, cuerpo = _pedir(puerto, ruta="/search?q=no_existe_en_ningun_lado")
    assert estado == 200
    assert '<p class="vacio">No matches.</p>' in cuerpo
    assert "<h2>Incomplete search (7)</h2>" in cuerpo
    assert "Skipped files: 2 unreadable files skipped, 1 file over the size limit skipped." in cuerpo
    for a in AVISOS_ESPERADOS:
        if a.proyecto != "ilegible":
            assert f"<strong><a href=\"/p/{a.proyecto}\">{a.proyecto}</a></strong>: {a.motivo}" in cuerpo
    assert "<strong><a href=\"/p/ilegible\">ilegible</a></strong>: 1 unreadable file skipped" in cuerpo
    assert "<strong><a href=\"/p/sin_codigo\">sin_codigo</a></strong>: code folder not found" in cuerpo
    assert "1 unreadable file skipped; 1 file over the size limit skipped" in cuerpo


def test_registro_ilegible_no_impide_buscar_en_el_mismo_proyecto(con_problemas, puerto):
    """'ilegible' has ADR-002-mala.md (bad UTF-8) and ADR-001-buena.md (valid UTF-8): ADR-001 is still found."""
    estado, _, cuerpo = _pedir(puerto, ruta="/search?q=" + quote("Buena"))
    assert estado == 200
    assert 'href="/p/ilegible/ADR-001"' in cuerpo
    assert "<strong><a href=\"/p/ilegible\">ilegible</a></strong>: 1 unreadable file skipped" in cuerpo


def test_registro_con_saltos_crlf_aparece_con_id_titulo_y_estado(dos_proyectos, puerto):
    crlf = "---\r\nid: T-077\r\ntitle: Zanahoria con CRLF\r\nstatus: todo\r\n---\r\ncuerpo\r\n"
    (dos_proyectos["m1"] / "tasks" / "T-077-crlf.md").write_bytes(crlf.encode("utf-8"))
    cuerpo = _pedir(puerto, ruta="/search?q=zanahoria")[2]
    assert ('<td class="id"><a href="/p/alfa/T-077">T-077</a></td><td>Zanahoria con CRLF</td><td>todo</td>'
            in cuerpo)


@pytest.mark.parametrize("consulta", ["%CC%81%CC%81", "%CC%81%20%CC%81", "%20%CC%81%CC%81%20"])
def test_consulta_sin_caracteres_buscables_pide_texto_valido(dos_proyectos, puerto, monkeypatch, consulta):
    def no_busca(*a, **k):
        raise AssertionError("must not search")
    monkeypatch.setattr(panel_busqueda, "_patron", no_busca)
    estado, _, cuerpo = _pedir(puerto, ruta=f"/search?q={consulta}")
    assert estado == 200 and "Enter valid text to search." in cuerpo and "No matches." not in cuerpo


def test_la_busqueda_usa_el_interprete_de_registros_y_lee_cada_archivo_una_vez(dos_proyectos, puerto, monkeypatch):
    from ratifact import registros
    leidos = []
    original = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: leidos.append(self.name) or original(self))
    llamadas = []
    interprete = registros._interpretar_registro
    monkeypatch.setattr(registros, "_interpretar_registro", lambda t: llamadas.append(1) or interprete(t))
    monkeypatch.setattr(registros, "_leer_registro", lambda r: (_ for _ in ()).throw(AssertionError(r)))
    assert _pedir(puerto, ruta="/search?q=facturacion")[0] == 200
    assert leidos.count("T-051-cierre.md") == 1 and len(llamadas) >= 5
