"""T-041 (ADR-065): objetivos de proyecto (OBJ-NNN, Hoshin Kanri).
Cada proyecto puede tener hasta 5 objetivos activos con una métrica, fijados solo con las palabras literales del
usuario, mostrados en get_context antes de # Open items, vinculables desde create_task y mostrados en el resumen de tarea (read_document)."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from conftest import log_git
from ratifact import registros

SEPARADOR = "\n\n---\n\n"
ADR_O_HIST = re.compile(r"ADR[- ]?\d{3}|\b[TtPp]-\d+\b")


def _objetivo(mem: Path, id_: str = "OBJ-001") -> Path:
    return next((mem / "objectives").glob(f"{id_}-*.md"))


def _bloque_objetivos(ctx: str) -> str | None:
    return next((p for p in ctx.split(SEPARADOR) if p.startswith("# Objectives")), None)


# ───────────────────────── criterio 1: registro OBJ-NNN y sin migración ─────────────────────────

def test_carpeta_se_crea_al_primer_objetivo_y_formato_del_registro(srv, proyecto):
    mem = proyecto["mem"]
    assert not (mem / "objectives").exists()
    assert "# Objectives" not in srv.get_context(project="demo")
    assert srv.list_documents(project="demo", folder=".project/objectives") == "(empty)"
    assert srv.read_document(project="demo", path="OBJ-1") == (
        "ERROR: OBJ-001 does not exist; there are no records in .project/objectives yet."
    )

    salida = srv.add_objective(
        project="demo",
        title="Reducir latencia de arranque",
        metric="p95 < 100ms en cold start",
        context="El arranque actual supera 400ms y frena el uso diario.",
        user_quote="Quiero que el arranque baje de 100ms en p95",
    )
    assert salida.startswith("OBJ-001 recorded · commit "), salida
    assert (mem / "objectives").is_dir()

    ruta = _objetivo(mem, "OBJ-001")
    assert ruta.name == "OBJ-001-reducir-latencia-de-arranque.md"
    meta, cuerpo = srv._leer_registro(ruta)
    assert meta["id"] == "OBJ-001"
    assert meta["title"] == "Reducir latencia de arranque"
    assert meta["metric"] == "p95 < 100ms en cold start"
    assert meta["status"] == "active"
    assert meta["date"] == dt.date.today().isoformat()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", meta["created"])
    assert "El arranque actual supera 400ms y frena el uso diario." in cuerpo
    assert "> Quiero que el arranque baje de 100ms en p95" in cuerpo


def test_add_objective_acepta_contexto_vacio(srv, proyecto):
    salida = srv.add_objective(
        project="demo",
        title="Publicar 1.1",
        metric="paquete publicado en PyPI",
        context="   ",
        user_quote="Fijemos como objetivo publicar la 1.1",
    )
    assert salida.startswith("OBJ-001 recorded · commit "), salida
    _, cuerpo = srv._leer_registro(_objetivo(proyecto["mem"], "OBJ-001"))
    assert "> Fijemos como objetivo publicar la 1.1" in cuerpo


# ───────────────────────── criterio 2: validaciones, vistas e idempotencia ─────────────────────────

@pytest.mark.parametrize("campo,valor", [
    ("title", ""), ("title", "   \n\t "),
    ("metric", ""), ("metric", "   "),
    ("user_quote", ""), ("user_quote", "  \n "),
])
def test_add_objective_rechaza_campos_obligatorios_vacios(srv, proyecto, campo, valor):
    commits = log_git(proyecto["mem"])
    kwargs = {
        "project": "demo",
        "title": "Objetivo válido",
        "metric": "métrica medible",
        "context": "contexto",
        "user_quote": "cita literal del usuario",
    }
    kwargs[campo] = valor
    salida = srv.add_objective(**kwargs)
    assert salida.startswith("ERROR:"), salida
    assert not (proyecto["mem"] / "objectives").exists()
    assert log_git(proyecto["mem"]) == commits


def test_add_objective_hace_commit_y_regenera_vistas(srv, proyecto):
    mem = proyecto["mem"]
    (mem / "DECISIONS.md").write_text("desactualizado\n", encoding="utf-8")
    commits_antes = log_git(mem)
    salida = srv.add_objective(
        project="demo",
        title="Cobertura completa",
        metric="100% de herramientas cubiertas",
        context="Evitar huecos",
        user_quote="Agreguemos cobertura completa como objetivo",
    )
    assert salida.startswith("OBJ-001 recorded · commit "), salida
    assert len(log_git(mem)) == len(commits_antes) + 1
    assert "# Decisions" in (mem / "DECISIONS.md").read_text(encoding="utf-8")
    assert "# Open items" in (mem / "OPEN.md").read_text(encoding="utf-8")


def test_add_objective_es_idempotente_y_registra_telemetria(srv, proyecto, entorno, monkeypatch):
    t0 = dt.datetime(2026, 6, 1, 12, 0, 0)
    monkeypatch.setattr(registros, "_ahora", lambda: t0)

    r1 = srv.add_objective(project="demo", title="  Bajar   Errores ", metric="0 errores internos",
                           context="c1", user_quote="cita 1")
    assert r1.startswith("OBJ-001 recorded · commit "), r1
    commits = log_git(proyecto["mem"])

    r2 = srv.add_objective(project="demo", title="bajar errores", metric="otra métrica",
                           context="c2", user_quote="cita 2")
    assert "OBJ-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert len(list((proyecto["mem"] / "objectives").glob("OBJ-*.md"))) == 1
    assert log_git(proyecto["mem"]) == commits

    filas = [json.loads(l) for l in Path(entorno["env"]["RATIFACT_LOG"]).read_text().splitlines()]
    propias = [f for f in filas if f["herramienta"] == "add_objective"]
    assert len(propias) == 2
    assert propias[0]["duplicado"] is False and propias[0]["error"] is False
    assert propias[1]["duplicado"] is True and propias[1]["error"] is False

    # fuera de la ventana crea uno nuevo
    monkeypatch.setattr(registros, "_ahora", lambda: t0 + dt.timedelta(minutes=srv.VENTANA_IDEMPOTENCIA_MINUTOS + 1))
    r3 = srv.add_objective(project="demo", title="bajar errores", metric="0 errores",
                           context="c3", user_quote="cita 3")
    assert r3.startswith("OBJ-002 recorded · commit "), r3


def test_add_objective_cerrado_no_cuenta_como_duplicado(srv, proyecto):
    srv.add_objective(project="demo", title="Mismo objetivo", metric="m1", context="c", user_quote="cita")
    srv.close_objective(project="demo", id="OBJ-001", status="dropped", resolution="cambió el foco")
    r2 = srv.add_objective(project="demo", title="Mismo objetivo", metric="m2", context="c2", user_quote="cita 2")
    assert r2.startswith("OBJ-002 recorded · commit "), r2
    assert srv.MARCA_DUPLICADO not in r2


# ───────────────────────── criterio 3: tope de 5 objetivos activos ─────────────────────────

def test_tope_de_cinco_activos_lista_todos_y_cerrados_no_cuentan(srv, proyecto):
    for i in range(1, 6):
        r = srv.add_objective(project="demo", title=f"Objetivo {i}", metric=f"métrica {i}",
                              context="c", user_quote=f"cita {i}")
        assert r.startswith(f"OBJ-00{i} recorded"), r

    # reintentar el 5.º dentro de la ventana sigue siendo idempotente
    reintento = srv.add_objective(project="demo", title="objetivo 5", metric="métrica 5",
                                  context="c", user_quote="cita 5")
    assert "OBJ-005" in reintento and srv.MARCA_DUPLICADO in reintento

    commits = log_git(proyecto["mem"])
    sexto = srv.add_objective(project="demo", title="Objetivo 6", metric="métrica 6",
                              context="c", user_quote="cita 6")
    assert sexto.startswith("ERROR:"), sexto
    for i in range(1, 6):
        assert f"OBJ-00{i}" in sexto, sexto
    assert len(list((proyecto["mem"] / "objectives").glob("OBJ-*.md"))) == 5
    assert log_git(proyecto["mem"]) == commits

    # cerrar uno libera cupo
    srv.close_objective(project="demo", id="OBJ-2", status="achieved", resolution="cumplido")
    sexto_ok = srv.add_objective(project="demo", title="Objetivo 6", metric="métrica 6",
                                 context="c", user_quote="cita 6")
    assert sexto_ok.startswith("OBJ-006 recorded · commit "), sexto_ok


# ───────────────────────── criterio 4: close_objective ─────────────────────────

@pytest.mark.parametrize("estado_cierre", ["achieved", "dropped"])
def test_close_objective_guarda_estado_fecha_y_resolucion(srv, proyecto, estado_cierre):
    mem = proyecto["mem"]
    srv.add_objective(project="demo", title="Meta", metric="m < 10", context="c", user_quote="cita")
    (mem / "OPEN.md").write_text("viejo\n", encoding="utf-8")
    commits = log_git(mem)

    salida = srv.close_objective(project="demo", id="obj-1", status=estado_cierre,
                                 resolution="Medido en producción con resultado favorable.")
    assert salida.startswith(f"OBJ-001 → {estado_cierre} · commit "), salida
    assert len(log_git(mem)) == len(commits) + 1
    assert "# Open items" in (mem / "OPEN.md").read_text(encoding="utf-8")

    meta, cuerpo = srv._leer_registro(_objetivo(mem, "OBJ-001"))
    hoy = dt.date.today().isoformat()
    assert meta["status"] == estado_cierre
    assert meta["closed"] == hoy
    assert f"## Resolution ({hoy})" in cuerpo
    assert "Medido en producción con resultado favorable." in cuerpo


def test_close_objective_errores_no_modifican_nada(srv, proyecto):
    mem = proyecto["mem"]
    assert srv.close_objective(project="demo", id="OBJ-001", status="achieved", resolution="r").startswith("ERROR:")

    srv.add_objective(project="demo", title="Meta", metric="m", context="c", user_quote="cita")
    ruta = _objetivo(mem, "OBJ-001")
    antes, commits = ruta.read_text(encoding="utf-8"), log_git(mem)

    mal_estado = srv.close_objective(project="demo", id="OBJ-001", status="closed", resolution="listo")
    assert mal_estado.startswith("ERROR:") and "achieved" in mal_estado and "dropped" in mal_estado
    assert srv.close_objective(project="demo", id="OBJ-001", status="active", resolution="reabrir").startswith("ERROR:")
    assert srv.close_objective(project="demo", id="OBJ-001", status="achieved", resolution="  ").startswith("ERROR:")
    assert srv.close_objective(project="demo", id="OBJ-099", status="achieved", resolution="r").startswith("ERROR:")
    assert ruta.read_text(encoding="utf-8") == antes and log_git(mem) == commits

    # ya cerrado: no se puede volver a cerrar ni cambiar de estado
    srv.close_objective(project="demo", id="OBJ-001", status="achieved", resolution="logrado")
    cerrado, commits_cerrado = ruta.read_text(encoding="utf-8"), log_git(mem)
    otra = srv.close_objective(project="demo", id="OBJ-001", status="dropped", resolution="descartar")
    assert otra.startswith("ERROR:"), otra
    assert ruta.read_text(encoding="utf-8") == cerrado and log_git(mem) == commits_cerrado


# ───────────────────────── criterios 5 y 6: create_task(objective) y resumen de tarea ─────────────────────────

def test_create_task_valida_normaliza_y_guarda_objective(srv, proyecto):
    mem = proyecto["mem"]
    srv.add_objective(project="demo", title="Arranque veloz", metric="p95 < 100ms", context="c", user_quote="cita")
    srv.add_objective(project="demo", title="Cerrado", metric="m", context="c", user_quote="cita 2")
    srv.close_objective(project="demo", id="OBJ-2", status="dropped", resolution="no va")

    commits = log_git(mem)
    assert srv.create_task(project="demo", title="T mala", goal="g", acceptance_criteria="c",
                           objective="OBJ-99").startswith("ERROR:")
    assert srv.create_task(project="demo", title="T cerrada", goal="g", acceptance_criteria="c",
                           objective="obj-2").startswith("ERROR:")
    assert srv.create_task(project="demo", title="T otro tipo", goal="g", acceptance_criteria="c",
                           objective="P-001").startswith("ERROR:")
    assert not list((mem / "tasks").glob("T-*.md")) and log_git(mem) == commits

    ok = srv.create_task(project="demo", title="Optimizar carga", goal="Bajar tiempo",
                         acceptance_criteria="pruebas verdes", objective="obj-1")
    assert ok.startswith("T-001 created"), ok
    tarea = next((mem / "tasks").glob("T-001-*.md"))
    meta, _ = srv._leer_registro(tarea)
    assert meta["objective"] == "OBJ-001"

    sin_obj = srv.create_task(project="demo", title="Sin objetivo", goal="g", acceptance_criteria="c", objective="  ")
    assert sin_obj.startswith("T-002 created"), sin_obj
    meta2, _ = srv._leer_registro(next((mem / "tasks").glob("T-002-*.md")))
    assert "objective" not in meta2


def test_resumen_de_tarea_muestra_objetivo_junto_al_goal_y_estado_si_cerro(srv, proyecto):
    mem = proyecto["mem"]
    srv.add_objective(project="demo", title="Arranque veloz", metric="p95 < 100ms", context="c", user_quote="cita")
    srv.create_task(project="demo", title="Optimizar carga", goal="Bajar tiempo de inicio",
                    acceptance_criteria="- p95 < 100ms", objective="OBJ-1")
    srv.create_task(project="demo", title="Otra tarea", goal="Sin objetivo", acceptance_criteria="- ok")

    brief_sin = srv.read_document(project="demo", path="T-002")
    assert "Objective:" not in brief_sin

    tarea = next((mem / "tasks").glob("T-001-*.md"))
    disco_antes = tarea.read_text(encoding="utf-8")

    brief_activo = srv.read_document(project="demo", path="T-001")
    assert "## Goal\nObjective: OBJ-001 · Arranque veloz → p95 < 100ms\n\nBajar tiempo de inicio" in brief_activo

    srv.close_objective(project="demo", id="OBJ-001", status="achieved", resolution="medido")
    brief_cerrado = srv.read_document(project="demo", path="T-001")
    assert "## Goal\nObjective: OBJ-001 · Arranque veloz → p95 < 100ms (achieved)\n\nBajar tiempo de inicio" in brief_cerrado
    assert tarea.read_text(encoding="utf-8") == disco_antes


# ───────────────────────── criterio 7: get_context con # Objectives (n) ─────────────────────────

def test_get_context_muestra_objetivos_antes_de_open_items_con_formato_exacto(srv, proyecto):
    srv.update_index(project="demo", content="# Demo\nResumen")
    srv.add_objective(project="demo", title="a" * 100, metric="b" * 100, context="c", user_quote="cita 1")
    srv.add_objective(project="demo", title="x" * 120, metric="y" * 120, context="c", user_quote="cita 2")
    srv.add_objective(project="demo", title="Cerrado", metric="no sale", context="c", user_quote="cita 3")
    srv.close_objective(project="demo", id="OBJ-3", status="achieved", resolution="listo")
    srv.add_pending(project="demo", topic="Pendiente", context="c", kind="actionable", next="Hacer")

    ctx = srv.get_context(project="demo")
    _, _, resto = ctx.partition("\n\n")
    partes = resto.split(SEPARADOR)
    idx_index = next(i for i, p in enumerate(partes) if p.startswith("# Demo"))
    idx_obj = next(i for i, p in enumerate(partes) if p.startswith("# Objectives"))
    idx_open = next(i for i, p in enumerate(partes) if p.startswith("# Open items"))
    assert idx_index < idx_obj < idx_open

    assert partes[idx_obj] == "\n".join([
        "# Objectives (2)",
        f"- OBJ-001 · {'a' * 100} → {'b' * 100}",
        f"- OBJ-002 · {'x' * 99}… → {'y' * 99}…",
    ])
    assert "OBJ-003" not in ctx and "no sale" not in ctx


def test_get_context_omite_bloque_cuando_todos_los_objetivos_estan_cerrados(srv, proyecto):
    srv.add_objective(project="demo", title="Temporal", metric="m", context="c", user_quote="cita")
    srv.close_objective(project="demo", id="OBJ-001", status="dropped", resolution="ya no aplica")
    assert _bloque_objetivos(srv.get_context(project="demo")) is None


# ───────────────────────── criterio 8: search, read_document y list_documents ─────────────────────────

def test_search_read_document_y_list_documents_reconocen_objetivos(srv, proyecto):
    mem = proyecto["mem"]
    srv.add_objective(project="demo", title="Zorro veloz", metric="p95 < 50ms", context="c1", user_quote="q1")
    srv.add_objective(project="demo", title="m" * 105, metric="m2", context="c2", user_quote="q2")
    srv.add_objective(project="demo", title="Tercer objetivo", metric="m3", context="c3", user_quote="q3")
    srv.close_objective(project="demo", id="OBJ-3", status="achieved", resolution="hecho")
    (mem / "objectives" / "notas.txt").write_text("hola", encoding="utf-8")

    # list_documents: compacto ID · status · title (tope 100) + otros archivos con ruta y tamaño
    listado = srv.list_documents(project="demo", folder=".project/objectives").splitlines()
    assert listado == [
        "OBJ-001 · active · Zorro veloz",
        f"OBJ-002 · active · {'m' * 99}…",
        "OBJ-003 · achieved · Tercer objetivo",
        ".project/objectives/notas.txt  (4 B)",
    ]

    # read_document por id (OBJ-3, obj-3, con carpeta, con slug equivocado) e inexistente
    real3 = _objetivo(mem, "OBJ-003")
    esperado3 = f"(→ .project/objectives/{real3.name})\n" + real3.read_text(encoding="utf-8").rstrip("\n")
    for ruta in ("OBJ-3", "obj-003", "objectives/OBJ-003.md", ".project/objectives/OBJ-003-otro-slug.md"):
        assert srv.read_document(project="demo", path=ruta) == esperado3
    assert srv.read_document(project="demo", path="OBJ-99") == "ERROR: OBJ-099 does not exist; the latest is OBJ-003."

    # search por id y por título
    por_id = srv.search(project="demo", query="OBJ-1").splitlines()
    assert por_id[0] == "OBJ-001 · active · Zorro veloz (.project/objectives/OBJ-001-zorro-veloz.md)"
    por_titulo = srv.search(project="demo", query="zorro").splitlines()
    assert por_titulo[0] == "OBJ-001 · active · Zorro veloz (.project/objectives/OBJ-001-zorro-veloz.md)"


# ───────────────────────── criterios 9 y 10: docstrings, ADR-043 y project_instructions ─────────────────────────

def test_docstrings_objetivos_explican_reglas_sin_adr(srv):
    herramientas = {t.name: t.description for t in asyncio.run(srv.mcp.list_tools())}
    assert {"add_objective", "close_objective"} <= set(herramientas)

    desc_add = herramientas["add_objective"]
    assert "user_quote" in desc_add and "literal" in desc_add.lower()
    assert "never" in desc_add.lower() and "initiative" in desc_add.lower()
    assert "5" in desc_add and "metric" in desc_add.lower()
    assert not ADR_O_HIST.search(desc_add), desc_add

    desc_close = herramientas["close_objective"]
    assert "achieved" in desc_close and "dropped" in desc_close
    assert not ADR_O_HIST.search(desc_close), desc_close


def test_project_instructions_incluye_regla_de_objetivos(srv, proyecto):
    salida = srv.project_instructions(project="demo")
    linea = next((l for l in salida.splitlines() if "add_objective" in l), None)
    assert linea is not None, salida
    for palabra in ("add_objective", "explicitly", "literal", "user_quote", "close_objective", "objective"):
        assert palabra in linea, linea
    assert not ADR_O_HIST.search(linea), linea
