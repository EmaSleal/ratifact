"""close_pending: la decisión va en su propio campo `decision` del frontmatter y en una línea del cuerpo, nunca dentro
del resumen `resolution`, y un resumen cortado termina en "…". Los registros cerrados antes no cambian y se leen igual."""
import re

import pytest

from conftest import log_git
from memoria_v1 import foto
from ratifact import informe
from web_comun import _pedir, puerto  # noqa: F401


def _abrir(srv, tema="Motor"):
    srv.add_pending(project="demo", topic=tema, context="c", kind="actionable", next="Elegir")


def _decidir(srv):
    srv.propose_decision(project="demo", title="Godot", decision="d", rationale="j")


def _archivo(mem, id_):
    return next((mem / "pending").glob(f"{id_}-*.md"))


def _partes(mem, id_):
    """(frontmatter como lista de líneas, cuerpo) tal como quedaron en disco."""
    _, cabecera, cuerpo = _archivo(mem, id_).read_text(encoding="utf-8").split("---\n", 2)
    return cabecera.splitlines(), cuerpo


def _valor(cabecera, clave):
    valores = [l[len(clave) + 2:] for l in cabecera if l.startswith(f"{clave}: ")]
    assert len(valores) == 1, cabecera
    return valores[0]


def _texto(largo):
    return "".join(chr(ord("a") + i % 26) for i in range(largo))


@pytest.mark.parametrize("con_decision", [True, False], ids=["con_decision", "sin_decision"])
@pytest.mark.parametrize("largo", [199, 200, 201, 1000])
def test_resumen_y_decision_segun_el_largo(srv, proyecto, largo, con_decision):
    _abrir(srv)
    _decidir(srv)
    texto = _texto(largo)

    srv.close_pending(project="demo", id="P-001", resolution=texto, decision_id="adr-1" if con_decision else "")

    cabecera, cuerpo = _partes(proyecto["mem"], "P-001")
    resumen = _valor(cabecera, "resolution")
    if largo <= 200:
        assert resumen == texto
    else:
        assert len(resumen) == 200 and resumen == texto[:199] + "…"
    seccion = f"## Resolution ({_valor(cabecera, 'closed')})\n{texto}\n"
    if con_decision:
        assert [l for l in cabecera if l.startswith("decision:")] == ["decision: ADR-001"]
        assert cuerpo.endswith(seccion + "\nDecision: ADR-001\n")
        assert cuerpo.count("Decision: ADR-001") == 1
    else:
        assert not [l for l in cabecera if l.startswith("decision")]
        assert cuerpo.endswith(seccion) and "Decision:" not in cuerpo


@pytest.mark.parametrize("cola", [99, 100], ids=["cabe_en_200", "pasa_de_200"])
def test_el_resumen_se_mide_con_los_espacios_unificados(srv, proyecto, cola):
    _abrir(srv)
    texto = "a" * 50 + "\n\n" + " " * 30 + "b" * 49 + "   \n\t" + "c" * cola
    unificado = "a" * 50 + " " + "b" * 49 + " " + "c" * cola
    assert len(texto) > 200 and len(unificado) == 101 + cola

    srv.close_pending(project="demo", id="P-001", resolution=texto)

    cabecera, cuerpo = _partes(proyecto["mem"], "P-001")
    assert _valor(cabecera, "resolution") == (unificado if cola == 99 else unificado[:199] + "…")
    assert cuerpo.endswith(f"## Resolution ({_valor(cabecera, 'closed')})\n{texto}\n")


def test_la_respuesta_nombra_la_decision_guardada(srv, proyecto):
    _abrir(srv, "Motor")
    _abrir(srv, "Audio")
    _decidir(srv)

    con = srv.close_pending(project="demo", id="P-001", resolution="Godot", decision_id="adr-1")
    sin = srv.close_pending(project="demo", id="P-002", resolution="Chiptune")

    assert re.fullmatch(r"P-001 → closed \(decision ADR-001\) · commit [0-9a-f]{7,}", con), con
    assert re.fullmatch(r"P-002 → closed · commit [0-9a-f]{7,}", sin), sin


def test_los_errores_con_una_resolucion_larga_no_escriben(srv, proyecto):
    _abrir(srv)
    _decidir(srv)
    antes, commits = foto(proyecto["mem"]), log_git(proyecto["mem"])

    salida = srv.close_pending(project="demo", id="P-001", resolution=_texto(1000), decision_id="adr-7")

    assert salida == "ERROR: decision_id ADR-007 does not exist; nothing was changed."
    assert foto(proyecto["mem"]) == antes and log_git(proyecto["mem"]) == commits
    srv.close_pending(project="demo", id="P-001", resolution="Godot", decision_id="adr-1")
    antes, commits = foto(proyecto["mem"]), log_git(proyecto["mem"])
    fecha = _valor(_partes(proyecto["mem"], "P-001")[0], "closed")

    salida = srv.close_pending(project="demo", id="P-001", resolution=_texto(1000), decision_id="adr-1")

    assert salida == f"ERROR: P-001 is already closed since {fecha}; nothing was changed."
    assert foto(proyecto["mem"]) == antes and log_git(proyecto["mem"]) == commits


# ───────────────────────── registros cerrados con el formato anterior ─────────────────────────

_LARGA = "x" * 192
ANTERIORES = {      # id -> (tema, resumen como lo dejaba el formato anterior, texto completo del cuerpo)
    "P-001": ("Viejo entero", "Chiptune (ADR-001)", "Chiptune"),
    "P-002": ("Viejo cortado", f"{_LARGA} (ADR-0", _LARGA),
}


def _escribir_anteriores(mem):
    (mem / "pending").mkdir(parents=True, exist_ok=True)
    for id_, (tema, resumen, completo) in ANTERIORES.items():
        (mem / "pending" / f"{id_}-{tema.lower().replace(' ', '-')}.md").write_text(
            f"---\nid: {id_}\ntopic: {tema}\nstatus: closed\ndate: 2026-10-01\nkind: actionable\nnext: x\n"
            f"closed: 2026-10-05\nresolution: {resumen}\n---\n# contexto\n\n## Resolution (2026-10-05)\n{completo}\n",
            encoding="utf-8")


def test_cerrar_otro_pendiente_no_toca_los_cerrados_antes(srv, proyecto):
    _escribir_anteriores(proyecto["mem"])
    antes = {id_: _archivo(proyecto["mem"], id_).read_bytes() for id_ in ANTERIORES}
    _abrir(srv, "Nuevo")
    _decidir(srv)

    assert "P-003 → closed" in srv.close_pending(project="demo", id="P-003", resolution=_texto(300),
                                                 decision_id="ADR-001")

    assert {id_: _archivo(proyecto["mem"], id_).read_bytes() for id_ in ANTERIORES} == antes


def test_registros_anteriores_y_nuevos_se_leen_igual(srv, proyecto, puerto, capsys):  # noqa: F811
    mem = proyecto["mem"]
    _escribir_anteriores(mem)
    _abrir(srv, "Nuevo")
    _abrir(srv, "Abierto")
    _decidir(srv)
    srv.close_pending(project="demo", id="P-003", resolution=_texto(300), decision_id="ADR-001")
    (mem / "tasks").mkdir(exist_ok=True)
    (mem / "tasks" / "T-001-x.md").write_text(
        "---\nid: T-001\ntitle: X\nstatus: merged\ndate: 2026-10-01\nresolves: P-001, P-002, P-003, P-004\n---\n# x\n",
        encoding="utf-8")
    temas = {"P-001": "Viejo entero", "P-002": "Viejo cortado", "P-003": "Nuevo"}

    for id_, tema in temas.items():
        ruta = _archivo(mem, id_)
        leido = srv.read_document(project="demo", path=id_)
        assert leido == f"(→ .project/pending/{ruta.name})\n" + "\n".join(ruta.read_text().splitlines())
        assert f"{id_} · closed · {tema}" in srv.search(project="demo", query=id_)
    assert "decision: ADR-001" in srv.read_document(project="demo", path="P-003")
    hallazgos = srv.search(project="demo", query="ADR-0")
    for id_ in temas:
        assert _archivo(mem, id_).name in hallazgos

    listado = srv.list_documents(project="demo", folder=".project/pending")
    for id_, tema in temas.items():
        assert f"{id_} · closed · {tema}" in listado

    abiertas, cerradas = (mem / "OPEN.md").read_text().split("## Recently closed")
    assert "P-004" in abiertas and not any(id_ in abiertas for id_ in temas)
    for id_, tema in temas.items():
        assert f"- {id_} {tema} (closed " in cerradas

    capsys.readouterr()
    informe.main([])
    higiene = capsys.readouterr().out.split("Open pending items referenced by merged tasks")[1]
    higiene = higiene.split("Latest errors")[0]
    assert "P-004: T-001" in higiene and not any(id_ in higiene for id_ in temas)

    for id_, tema in temas.items():
        estado, _, pagina = _pedir(puerto, ruta=f"/p/demo/{id_}")
        assert estado == 200 and tema in pagina and "status: closed" in pagina
    assert "(ADR-0\n" in _pedir(puerto, ruta="/p/demo/P-002")[2]
    nueva = _pedir(puerto, ruta="/p/demo/P-003")[2]
    assert "decision: ADR-001\n" in nueva and "Decision: ADR-001" in nueva and "…\n" in nueva
