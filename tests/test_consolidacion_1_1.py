"""Consolidación del contrato en 1.1 (ADR-066): 31 → 27 herramientas. read_task, accept_decisions, list_tasks e
init_memory se retiran sin alias; sus capacidades pasan a read_document, accept_decision, list_documents y
register_project, y propose_decision gana `supersedes`."""
from __future__ import annotations

import asyncio
import subprocess

import pytest

from conftest import log_git
from test_multirepo import multi  # noqa: F401  (fixture)

RETIRADAS = ("read_task", "accept_decisions", "list_tasks", "init_memory")

TAREA_CONGELADA = """---
id: T-025
title: Bloqueo fiscal
status: in_review
reviews: 1
---
# T-025 — Bloqueo fiscal

## Goal

Bloquear facturas emitidas.

## Acceptance criteria

1. Criterio uno.

## Applicable decisions

ADR-029

## Amendments

### Amendment 1 · 2026-10-17 12:00
**Additional criteria**
2. Criterio enmendado.

## How to verify

From the repository root: `./mvnw test`

## Result

### 2026-10-17 · in_review
primer resultado
### Review 1 · 2026-10-17 · changes_requested
Fix on the SAME branch.

**Findings**
revision-uno

### 2026-10-18 · in_review
segundo resultado
"""

BRIEF_MAIN = (
    '(→ .project/tasks/T-025-bloqueo-fiscal.md)\n---\nid: T-025\ntitle: Bloqueo fiscal\nstatus: in_review\n'
    'reviews: 1\n---\n# T-025 — Bloqueo fiscal\n\n## Goal\n\nBloquear facturas emitidas.\n\n'
    '## Acceptance criteria\n\n1. Criterio uno.\n\n## Applicable decisions\n\nADR-029 (missing)\n\n'
    '## Amendments\n\n### Amendment 1 · 2026-10-17 12:00\n**Additional criteria**\n2. Criterio enmendado.\n\n'
    '## How to verify\n\nFrom the repository root: `./mvnw test`\n\n'
    "Content language: en — write the content of the records you save (decisions, pending items, tasks, sessions, "
    "INDEX) in this language; the conversation stays in the user's language.\n"
    "Language rule: talk to the user in the language of their own messages (not of tools, skills or this response); "
    "write saved records in the content language above.\n\n"
    '## Result — latest Result (lines 41–42)\n### 2026-10-18 · in_review\nsegundo resultado\n\n'
    '## Other Result/Review blocks (2) — read one with read_document("demo", '
    '".project/tasks/T-025-bloqueo-fiscal.md", from_line, to_line)\n'
    '- ### 2026-10-17 · in_review · lines 33–34 · 43 chars\n'
    '- ### Review 1 · 2026-10-17 · changes_requested · lines 35–39 · 96 chars'
)


def _tarea(proyecto):
    ruta = proyecto["mem"] / "tasks" / "T-025-bloqueo-fiscal.md"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(TAREA_CONGELADA)
    return ruta


# ───────────────────────── criterio 3: read_document reemplaza a read_task ─────────────────────────

@pytest.mark.parametrize("ruta", ["T-025", "T-25", ".project/tasks/T-025-bloqueo-fiscal.md"])
def test_read_document_de_tarea_devuelve_el_brief_de_main_tras_el_aviso(srv, proyecto, ruta):
    """El aviso que exige el contrato se conserva, sin nombrar la herramienta retirada; todo lo que sigue es, byte a
    byte, lo que devolvía read_task en main para la misma memoria."""
    real = _tarea(proyecto)
    salida = srv.read_document(project="demo", path=ruta)
    aviso, _, resto = salida.partition("\n")
    assert aviso == ("Task file: showing the working brief. For the full file, call read_document with an explicit "
                     f"range (from_line=1, to_line={len(real.read_text().splitlines())}).")
    assert resto == BRIEF_MAIN
    assert "read_task" not in salida


# ───────────────────────── criterio 7 (en proceso): las 4 ya no están registradas ─────────────────────────

def test_las_herramientas_retiradas_no_estan_registradas(srv):
    nombres = {t.name for t in asyncio.run(srv.mcp.list_tools())}
    assert len(nombres) == 27 and not nombres & set(RETIRADAS)
    assert {"read_document", "accept_decision", "list_documents", "register_project", "propose_decision"} <= nombres


# ───────────────────────── criterio 2: propose_decision(supersedes) ─────────────────────────

def _proponer(srv, titulo, **kw):
    return srv.propose_decision(project="demo", title=titulo, decision="d", rationale="r", **kw)


def _meta(proyecto, id_):
    from ratifact.registros import _leer_registro
    return _leer_registro(next((proyecto["mem"] / "decisions").glob(f"{id_}-*.md")))[0]


def test_supersedes_queda_proposed_y_aceptar_sustituye_en_un_solo_commit(srv, proyecto):
    _proponer(srv, "Primera")
    srv.accept_decision(project="demo", id="ADR-001", user_quote="ok")
    salida = _proponer(srv, "Segunda", supersedes="adr-1")
    assert "ADR-002 recorded as proposed" in salida and "ADR-001" in salida
    assert _meta(proyecto, "ADR-001")["status"] == "accepted"        # proponer no sustituye nada
    assert _meta(proyecto, "ADR-002")["status"] == "proposed"
    antes = log_git(proyecto["mem"])
    salida = srv.accept_decision(project="demo", id="ADR-002", user_quote="acepto la segunda")
    assert "ADR-002 → accepted" in salida and "ADR-001" in salida
    despues = log_git(proyecto["mem"])
    assert len(despues) == len(antes) + 1 and despues[0] == "memoria: ADR-002 accepted (supersedes ADR-001)"
    vieja, nueva = _meta(proyecto, "ADR-001"), _meta(proyecto, "ADR-002")
    assert vieja["status"] == "superseded" and vieja["superseded_by"] == "ADR-002"
    assert nueva["status"] == "accepted" and nueva["supersedes"] == "ADR-001"
    cambiados = subprocess.run(["git", "-C", str(proyecto["mem"]), "show", "--stat", "--format=", "HEAD"],
                               capture_output=True, text=True).stdout
    assert "ADR-001-" in cambiados and "ADR-002-" in cambiados and "DECISIONS.md" in cambiados
    vista = (proyecto["mem"] / "DECISIONS.md").read_text()
    assert "superseded by ADR-002" in vista
    assert next(l for l in vista.splitlines() if "**ADR-002**" in l).endswith(" · supersedes ADR-001")


@pytest.mark.parametrize("preparar,valor", [
    ("nada", "ADR-009"),            # no existe
    ("proposed", "ADR-002"),        # existe pero sigue proposed
    ("superseded", "ADR-001"),      # ya superseded
    ("accepted", "T-001"),          # no es una ADR
])
def test_supersedes_invalido_da_error_y_no_escribe_nada(srv, proyecto, preparar, valor):
    _proponer(srv, "Primera")
    _proponer(srv, "Segunda")
    srv.accept_decision(project="demo", id="ADR-001", user_quote="ok")
    if preparar == "superseded":
        srv.supersede_decision(project="demo", old_id="ADR-001", new_id="ADR-002")
    antes = (log_git(proyecto["mem"]), sorted(p.name for p in (proyecto["mem"] / "decisions").iterdir()))
    salida = _proponer(srv, "Tercera", supersedes=valor)
    assert salida.startswith("ERROR") and valor in salida and "nothing was created" in salida
    assert (log_git(proyecto["mem"]), sorted(p.name for p in (proyecto["mem"] / "decisions").iterdir())) == antes


def test_aceptar_revalida_que_la_sustituida_siga_accepted(srv, proyecto):
    for t in ("Primera", "Otra"):
        _proponer(srv, t)
    srv.accept_decision(project="demo", id="ADR-001", user_quote="ok")
    _proponer(srv, "Tercera", supersedes="ADR-001")
    srv.supersede_decision(project="demo", old_id="ADR-001", new_id="ADR-002")     # cambió tras proponer
    antes = log_git(proyecto["mem"])
    salida = srv.accept_decision(project="demo", id="ADR-003", user_quote="ok")
    assert salida.startswith("ERROR") and "ADR-001" in salida and "none was accepted" in salida
    assert _meta(proyecto, "ADR-003")["status"] == "proposed" and log_git(proyecto["mem"]) == antes


def test_dos_propuestas_del_mismo_lote_no_pueden_sustituir_a_la_misma(srv, proyecto):
    _proponer(srv, "Base")
    srv.accept_decision(project="demo", id="ADR-001", user_quote="ok")
    _proponer(srv, "Uno", supersedes="ADR-001")
    _proponer(srv, "Dos", supersedes="ADR-001")
    salida = srv.accept_decision(project="demo", id=["ADR-002", "ADR-003"], user_quote="acepto ambas")
    assert salida.startswith("ERROR") and "ADR-001" in salida and "none was accepted" in salida
    assert _meta(proyecto, "ADR-002")["status"] == "proposed" and _meta(proyecto, "ADR-001")["status"] == "accepted"


# ───────────────────────── criterio 4: accept_decision con varios ids ─────────────────────────

def test_accept_decision_con_varios_ids_acepta_todos_en_un_commit(srv, proyecto):
    for t in "ABC":
        _proponer(srv, t)
    antes = log_git(proyecto["mem"])
    salida = srv.accept_decision(project="demo", id=["adr-001", "ADR-002", "ADR-001"], user_quote="confirmo 1 y 2")
    assert "2 → accepted (ADR-001, ADR-002)" in salida
    despues = log_git(proyecto["mem"])
    assert len(despues) == len(antes) + 1 and despues[0].startswith("memoria: 2 decisions accepted in batch")
    texto = next((proyecto["mem"] / "decisions").glob("ADR-002*.md")).read_text()
    assert ", batch)" in texto and "> confirmo 1 y 2" in texto
    assert _meta(proyecto, "ADR-003")["status"] == "proposed"


@pytest.mark.parametrize("ids,culpable", [(["ADR-001", "ADR-099"], "ADR-099"), (["ADR-001", "ADR-002"], "ADR-002")])
def test_accept_decision_en_lote_es_todo_o_nada_y_nombra_al_culpable(srv, proyecto, ids, culpable):
    for t in "AB":
        _proponer(srv, t)
    srv.accept_decision(project="demo", id="ADR-002", user_quote="ok")
    antes = log_git(proyecto["mem"])
    salida = srv.accept_decision(project="demo", id=ids, user_quote="ok")
    assert salida.startswith("ERROR") and culpable in salida and "none was accepted" in salida
    assert _meta(proyecto, "ADR-001")["status"] == "proposed" and log_git(proyecto["mem"]) == antes


def test_accept_decision_lista_vacia_exceso_y_cita_obligatoria(srv, proyecto):
    _proponer(srv, "A")
    assert "empty" in srv.accept_decision(project="demo", id=[], user_quote="ok")
    assert "At most 30" in srv.accept_decision(project="demo", id=[f"ADR-{i:03d}" for i in range(1, 32)],
                                               user_quote="ok")
    assert srv.accept_decision(project="demo", id=["ADR-001", "ADR-002"], user_quote="").startswith("ERROR:")


def test_accept_decision_con_un_solo_id_funciona_como_siempre(srv, proyecto):
    _proponer(srv, "A")
    _proponer(srv, "B")
    assert srv.accept_decision(project="demo", id="ADR-001", user_quote="ok").startswith("ADR-001 → accepted · commit ")
    assert srv.accept_decision(project="demo", id=["ADR-002"], user_quote="ok").startswith("1 → accepted (ADR-002) · ")
    assert "## Acceptance (" in next((proyecto["mem"] / "decisions").glob("ADR-001*.md")).read_text()
    assert ", batch)" not in next((proyecto["mem"] / "decisions").glob("ADR-001*.md")).read_text()      # un id: sin lote
    assert "only proposed decisions can be accepted" in srv.accept_decision(project="demo", id="ADR-001",
                                                                            user_quote="ok")


# ───────────────────────── criterio 5: list_documents sobre tasks ─────────────────────────

def _tareas(srv, proyecto):
    for t in ("Uno", "Dos", "Tres"):
        srv.create_task(project="demo", title=t, goal="g", acceptance_criteria="c")
    for id_, estado in (("T-002", "merged"), ("T-003", "discarded")):
        ruta = next((proyecto["mem"] / "tasks").glob(f"{id_}-*.md"))
        ruta.write_text(ruta.read_text().replace("status: todo", f"status: {estado}", 1))


def test_list_documents_de_tareas_muestra_rama_y_solo_abiertas(srv, proyecto):
    _tareas(srv, proyecto)
    assert srv.list_documents(project="demo", folder=".project/tasks") == "T-001 · todo · t-001-uno · Uno"
    todas = srv.list_documents(project="demo", folder=".project/tasks/", include_closed=True).splitlines()
    assert todas == ["T-001 · todo · t-001-uno · Uno", "T-002 · merged · t-002-dos · Dos",
                     "T-003 · discarded · t-003-tres · Tres"]


def test_list_documents_de_tareas_sin_rama_y_sin_abiertas(srv, proyecto):
    _tareas(srv, proyecto)
    ruta = next((proyecto["mem"] / "tasks").glob("T-001-*.md"))
    ruta.write_text(ruta.read_text().replace("branch: t-001-uno\n", ""))
    assert srv.list_documents(project="demo", folder=".project/tasks") == "T-001 · todo · - · Uno"
    ruta.write_text(ruta.read_text().replace("status: todo", "status: merged", 1))
    sin = srv.list_documents(project="demo", folder=".project/tasks")
    assert "include_closed=True" in sin and "T-00" not in sin


def test_list_documents_de_tareas_en_multirepo_muestra_el_repo(srv, multi):
    srv.create_task(project="fractall", title="Consecutivos", goal="o", acceptance_criteria="c", repo="backend")
    assert srv.list_documents(project="fractall", folder=".project/tasks") == \
        "T-001 · todo · t-001-consecutivos in backend/ · Consecutivos"


def test_include_closed_en_otra_carpeta_es_un_error_de_validacion(srv, proyecto):
    salida = srv.list_documents(project="demo", folder="docs", include_closed=True)
    assert salida.startswith("ERROR") and "include_closed" in salida and ".project/tasks" in salida
    assert not srv.list_documents(project="demo", folder="docs").startswith("ERROR")
    assert srv.list_documents(project="demo", folder=".project/decisions", include_closed=True).startswith("ERROR")


# ───────────────────────── criterio 6: register_project cubre init_memory ─────────────────────────

def test_register_project_inicializa_un_proyecto_registrado_sin_memoria(srv, proyecto):
    import shutil
    shutil.rmtree(proyecto["mem"])
    salida = srv.register_project(name="demo", path=str(proyecto["repo"]))
    assert not salida.startswith("ERROR") and "already registered" in salida and "Memory initialized" in salida
    assert "project_instructions" not in salida.splitlines()[0] and "demo" in salida
    assert (proyecto["mem"] / "INDEX.md").exists() and (proyecto["mem"] / "decisions").is_dir()
    assert (proyecto["mem"] / ".git").exists() and log_git(proyecto["mem"])


def test_register_project_registrado_con_memoria_sigue_siendo_error(srv, proyecto):
    antes = log_git(proyecto["mem"])
    salida = srv.register_project(name="demo", path=str(proyecto["repo"]))
    assert salida.startswith("ERROR") and "already registered" in salida and log_git(proyecto["mem"]) == antes


# ───────────────────────── criterio 8: ningún texto vigente nombra las herramientas retiradas ─────────────────────

# Menciones históricas permitidas: el mapa v0 → v1 (vocabulario), el bloque que generaba 1.0.x y que `ratifact install`
# reemplaza (plantillas) y las guías de migración.
HISTORICOS = {"ratifact/vocabulario.py", "ratifact/plantillas.py", "docs/upgrade-v1.md", "docs/v1-english-naming.md"}


def test_ningun_texto_vigente_nombra_las_herramientas_retiradas():
    import re
    from conftest import RAIZ_REPO
    patron = re.compile("|".join(RETIRADAS))
    archivos = [*(RAIZ_REPO / "ratifact").rglob("*.py"), *(RAIZ_REPO / "ratifact" / "skills").rglob("*.md"),
                *(RAIZ_REPO / "docs").glob("*.md"), RAIZ_REPO / "README.md", RAIZ_REPO / "LEEME.md",
                RAIZ_REPO / "AGENTS.md", RAIZ_REPO / "run-task.md"]
    sobran = {f.relative_to(RAIZ_REPO).as_posix() for f in archivos if patron.search(f.read_text(encoding="utf-8"))}
    assert sobran <= HISTORICOS, sorted(sobran - HISTORICOS)
