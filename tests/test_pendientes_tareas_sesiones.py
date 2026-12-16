"""Pendientes, tareas para el agente de código, sesiones, índice y contexto inicial."""
from conftest import log_git


def test_pendiente_abrir_y_cerrar(srv, proyecto):
    assert "P-001 recorded" in srv.add_pending(project="demo", topic="Parry", context="Sin decidir",
                                               kind="actionable", next="Decidir ventana de parry", owner="Emanuel")
    abiertas = (proyecto["mem"] / "OPEN.md").read_text()
    assert "P-001" in abiertas and "owner: Emanuel" in abiertas
    for t in ("A", "B", "C"):      # decision_id debe existir (P-012)
        srv.propose_decision(project="demo", title=t, decision="d", rationale="j")
    assert "P-001 → closed" in srv.close_pending(project="demo", id="P-001", resolution="Fuera del prototipo", decision_id="ADR-003")
    abiertas = (proyecto["mem"] / "OPEN.md").read_text()
    assert "- (none)" in abiertas.split("## Recently closed")[0] and "P-001 Parry (closed" in abiertas


def test_cerradas_recientes_se_limitan_y_no_inflan_el_contexto(srv, proyecto):
    for i in range(7):
        srv.add_pending(project="demo", topic=f"T{i}", context="c", kind="actionable", next=f"Hacer {i}")
        srv.close_pending(project="demo", id=f"P-00{i + 1}", resolution="x" * 500)
    cerradas = (proyecto["mem"] / "OPEN.md").read_text().split("## Recently closed")[1]
    assert cerradas.count("\n- P-") == 5 and "xxxx" not in cerradas


def test_ciclo_de_una_tarea(srv, proyecto):
    srv.propose_decision(project="demo", title="Godot", decision="d", rationale="j")     # `decisions` debe existir (P-012)
    salida = srv.create_task(project="demo", title="Ranuras de forma", goal="Dos ranuras",
                                 acceptance_criteria="- pruebas verdes", decisions="ADR-001", out_of_scope="Golem")
    assert "T-001 created" in salida and "/run-task T-001" in salida
    assert srv.update_task(project="demo", id="T-001", status="inventado").startswith("ERROR:")
    srv.update_task(project="demo", id="T-001", status="in_progress")
    srv.update_task(project="demo", id="T-001", status="in_review", result="740/740 verdes", commit="abc123")
    texto = next((proyecto["mem"] / "tasks").glob("T-001*.md")).read_text()
    assert "status: in_review" in texto and "740/740 verdes" in texto and "commit: abc123" in texto
    assert "T-001 · in_review · t-001-ranuras-de-forma · Ranuras de forma" in srv.list_documents(
        project="demo", folder=".project/tasks")
    srv.update_task(project="demo", id="T-001", status="merged")
    assert srv.list_documents(project="demo", folder=".project/tasks").startswith("(no open tasks;")
    assert "T-001 · merged · " in srv.list_documents(project="demo", folder=".project/tasks", include_closed=True)


def test_sesion_e_indice(srv, proyecto):
    assert "Session logged" in srv.log_session(project="demo", summary="Se decidió X")
    assert "Se decidió X" in next((proyecto["mem"] / "sessions").glob("*.md")).read_text()
    assert srv.update_index(project="demo", content="x" * 7000).startswith("ERROR:")
    assert "updated" in srv.update_index(project="demo", content="# Demo\nEstado: fase A")


def test_contexto_incluye_indice_abiertas_propuestas_y_tareas(srv, proyecto):
    srv.update_index(project="demo", content="# Demo\nEstado: fase A")
    srv.propose_decision(project="demo", title="X", decision="d", rationale="j")
    srv.create_task(project="demo", title="T", goal="o", acceptance_criteria="c")
    ctx = srv.get_context(project="demo")
    assert "Estado: fase A" in ctx and "# Open items (0)" in ctx
    assert "awaiting the user's acceptance: ADR-001" in ctx and "T-001" in ctx


def test_aviso_de_indice_desactualizado(srv, proyecto):
    srv.update_index(project="demo", content="# Demo")
    assert "desactualizado" not in srv.get_context(project="demo")
    for i in range(srv.UMBRAL_INDICE):
        srv.add_pending(project="demo", topic=f"T{i}", context="c", kind="actionable", next=f"Paso {i}")
    assert "INDEX.md is out of date" in srv.get_context(project="demo")
    srv.update_index(project="demo", content="# Demo al día")
    assert "desactualizado" not in srv.get_context(project="demo")


def _tarea_en_revision(srv):
    srv.create_task(project="demo", title="Tope NC", goal="o", acceptance_criteria="1. c")
    srv.update_task(project="demo", id="T-001", status="in_progress")
    srv.update_task(project="demo", id="T-001", status="in_review", result="652 verdes", commit="c4eae6a")


def test_devolver_tarea_deja_revision_estructurada(srv, proyecto):
    """Hallazgo Fractall T-001: devolver con 'pendiente' confundía al agente (rama con commit + tarea 'pendiente')."""
    _tarea_en_revision(srv)
    assert srv.request_changes(project="demo", id="T-001", findings=" ").startswith("ERROR:")
    salida = srv.request_changes(project="demo", id="T-001", findings="Criterio 3 falla: fuga de tenant",
                                additional_criteria="6. 409 con mensaje fijo")
    assert "T-001 → changes_requested (review 1)" in salida and "/run-task T-001" in salida
    ruta = next((proyecto["mem"] / "tasks").glob("T-001*.md"))
    meta, cuerpo = srv._leer_registro(ruta)
    assert meta["status"] == "changes_requested" and meta["reviews"] == "1"
    assert "### Review 1 · " in cuerpo and "· changes_requested\n" in cuerpo and "SAME branch `t-001-tope-nc`" in cuerpo and "commit c4eae6a" in cuerpo
    assert "**Findings**\nCriterio 3 falla" in cuerpo
    assert "**Additional criteria**\n6. 409 con mensaje fijo" in cuerpo
    assert cuerpo.index("652 verdes") < cuerpo.index("### Review 1")      # historial en orden
    assert "T-001 · changes_requested · t-001-tope-nc · Tope NC" in srv.list_documents(project="demo", folder=".project/tasks")
    assert log_git(proyecto["mem"])[0] == "memoria: T-001 → changes_requested (review 1)"
    # segunda vuelta: el agente corrige y vuelve a revisión; una nueva devolución numera la revisión 2
    srv.update_task(project="demo", id="T-001", status="in_progress")
    assert srv.request_changes(project="demo", id="T-001", findings="x").startswith("ERROR:")   # aún en curso
    srv.update_task(project="demo", id="T-001", status="in_review", result="corregido")
    assert "review 2" in srv.request_changes(project="demo", id="T-001", findings="falta javadoc")


def test_no_se_devuelve_por_atajos(srv, proyecto):
    _tarea_en_revision(srv)
    assert "request_changes" in srv.update_task(project="demo", id="T-001", status="todo")
    assert "request_changes" in srv.update_task(project="demo", id="T-001", status="changes_requested")
    meta, _ = srv._leer_registro(next((proyecto["mem"] / "tasks").glob("T-001*.md")))
    assert meta["status"] == "in_review"


# ───────────────────────── T-037 (ADR-061): clasificación GTD de pendientes ─────────────────────────

def test_add_pending_rechaza_kind_invalido_sin_crear_nada(srv, proyecto):
    commits = log_git(proyecto["mem"])
    salida = srv.add_pending(project="demo", topic="Tema", context="c", kind="later", next="algo")
    assert salida.startswith("ERROR:"), salida
    for valido in ("actionable", "waiting", "incubated"):
        assert valido in salida, salida
    assert not list((proyecto["mem"] / "pending").glob("P-*.md"))
    assert log_git(proyecto["mem"]) == commits


def test_add_pending_exige_next_en_actionable_y_waiting_y_permite_vacio_en_incubated(srv, proyecto):
    commits = log_git(proyecto["mem"])
    for clase in ("actionable", "waiting"):
        for vacio in ("", "   \t "):
            salida = srv.add_pending(project="demo", topic="Tema", context="c", kind=clase, next=vacio)
            assert salida.startswith("ERROR:"), (clase, vacio, salida)
    assert not list((proyecto["mem"] / "pending").glob("P-*.md"))
    assert log_git(proyecto["mem"]) == commits

    salida = srv.add_pending(project="demo", topic="Idea futura", context="c", kind="incubated", next="")
    assert "P-001 recorded" in salida, salida
    meta, _ = srv._leer_registro(next((proyecto["mem"] / "pending").glob("P-001-*.md")))
    assert meta["kind"] == "incubated" and meta["next"] == "" and "review" not in meta


def test_add_pending_waiting_valida_y_guarda_review(srv, proyecto):
    commits = log_git(proyecto["mem"])
    for mala in ("Esperar API · review: 2026-13-40", "Esperar API · review: 2026-02-29"):
        salida = srv.add_pending(project="demo", topic="API", context="c", kind="waiting", next=mala)
        assert salida.startswith("ERROR:"), (mala, salida)
    assert not list((proyecto["mem"] / "pending").glob("P-*.md"))
    assert log_git(proyecto["mem"]) == commits

    con_rev = srv.add_pending(project="demo", topic="API", context="c", kind="waiting",
                              next="Esperar ops · review: 2026-11-15")
    assert "P-001 recorded" in con_rev, con_rev
    meta1, _ = srv._leer_registro(next((proyecto["mem"] / "pending").glob("P-001-*.md")))
    assert meta1["kind"] == "waiting" and meta1["next"] == "Esperar ops · review: 2026-11-15"
    assert meta1["review"] == "2026-11-15"

    sin_rev = srv.add_pending(project="demo", topic="Proveedor", context="c", kind="waiting",
                              next="Esperar respuesta")
    assert "P-002 recorded" in sin_rev, sin_rev
    meta2, _ = srv._leer_registro(next((proyecto["mem"] / "pending").glob("P-002-*.md")))
    assert meta2["kind"] == "waiting" and meta2["next"] == "Esperar respuesta" and "review" not in meta2


def test_add_pending_guarda_kind_next_y_conserva_idempotencia(srv, proyecto):
    r1 = srv.add_pending(project="demo", topic="Parry", context="Sin decidir", kind="actionable",
                         next="Escribir pruebas")
    assert "P-001 recorded" in r1, r1
    meta, _ = srv._leer_registro(next((proyecto["mem"] / "pending").glob("P-001-*.md")))
    assert meta["kind"] == "actionable" and meta["next"] == "Escribir pruebas" and "review" not in meta
    commits = log_git(proyecto["mem"])

    r2 = srv.add_pending(project="demo", topic="  parry ", context="Otro", kind="waiting", next="Esperar")
    assert "P-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert len(list((proyecto["mem"] / "pending").glob("P-*.md"))) == 1
    assert log_git(proyecto["mem"]) == commits


def test_classify_pending_actualiza_clase_elimina_review_y_registra_historial(srv, proyecto):
    import datetime as dt
    hoy = dt.date.today().isoformat()
    srv.add_pending(project="demo", topic="Migración", context="Contexto inicial", kind="waiting",
                    next="Esperar ops · review: 2026-11-15")
    commits_antes = len(log_git(proyecto["mem"]))

    salida = srv.classify_pending(project="demo", id="p-1", kind="actionable", next="Ejecutar migración")
    assert salida.startswith("P-001 → actionable · commit "), salida
    assert len(log_git(proyecto["mem"])) == commits_antes + 1
    assert "P-001" in (proyecto["mem"] / "OPEN.md").read_text()

    ruta = next((proyecto["mem"] / "pending").glob("P-001-*.md"))
    meta, cuerpo = srv._leer_registro(ruta)
    assert meta["kind"] == "actionable" and meta["next"] == "Ejecutar migración" and "review" not in meta
    assert f"## Classification ({hoy})" in cuerpo
    assert "waiting" in cuerpo and "Esperar ops · review: 2026-11-15" in cuerpo

    assert srv.classify_pending(project="demo", id="P-001", kind="incubated", next="").startswith(
        "P-001 → incubated · commit ")
    meta2, cuerpo2 = srv._leer_registro(ruta)
    assert meta2["kind"] == "incubated" and meta2["next"] == "" and "review" not in meta2
    assert cuerpo2.count(f"## Classification ({hoy})") == 2
    assert "actionable" in cuerpo2 and "Ejecutar migración" in cuerpo2

    assert srv.classify_pending(project="demo", id="P-001", kind="waiting",
                                next="Esperar cliente · review: 2026-12-20").startswith("P-001 → waiting · commit ")
    meta3, cuerpo3 = srv._leer_registro(ruta)
    assert meta3["kind"] == "waiting" and meta3["review"] == "2026-12-20"
    assert "incubated" in cuerpo3


def test_classify_pending_validaciones_y_errores_no_modifican_nada(srv, proyecto):
    srv.add_pending(project="demo", topic="Motor", context="c", kind="actionable", next="Hacer prueba")
    ruta = next((proyecto["mem"] / "pending").glob("P-001-*.md"))
    antes, commits = ruta.read_text(), log_git(proyecto["mem"])

    mala_clase = srv.classify_pending(project="demo", id="P-001", kind="otro", next="x")
    assert mala_clase.startswith("ERROR:") and all(k in mala_clase for k in ("actionable", "waiting", "incubated"))
    assert srv.classify_pending(project="demo", id="P-001", kind="actionable", next="  ").startswith("ERROR:")
    assert srv.classify_pending(project="demo", id="P-001", kind="waiting", next="").startswith("ERROR:")
    assert srv.classify_pending(project="demo", id="P-001", kind="waiting",
                                next="Esperar · review: 2026-13-40").startswith("ERROR:")
    assert srv.classify_pending(project="demo", id="P-099", kind="actionable", next="x").startswith("ERROR:")
    assert ruta.read_text() == antes and log_git(proyecto["mem"]) == commits

    srv.close_pending(project="demo", id="P-001", resolution="listo")
    cerrado, commits_cerrado = ruta.read_text(), log_git(proyecto["mem"])
    salida = srv.classify_pending(project="demo", id="P-001", kind="waiting", next="Esperar")
    assert salida.startswith("ERROR:"), salida
    assert ruta.read_text() == cerrado and log_git(proyecto["mem"]) == commits_cerrado


def test_pendiente_antiguo_sin_kind_se_lee_reclasifica_y_cierra(srv, proyecto):
    import datetime as dt
    carpeta = proyecto["mem"] / "pending"
    carpeta.mkdir(parents=True, exist_ok=True)
    p1 = carpeta / "P-001-viejo.md"
    p1.write_text("---\nid: P-001\ntopic: Tema viejo\nstatus: open\ndate: 2026-09-01\n---\nContexto viejo\n",
                  encoding="utf-8")
    p2 = carpeta / "P-002-otro-viejo.md"
    p2.write_text("---\nid: P-002\ntopic: Otro viejo\nstatus: open\ndate: 2026-09-02\n---\nOtro contexto\n",
                  encoding="utf-8")

    assert "Contexto viejo" in srv.read_document(project="demo", path="P-001")
    ctx = srv.get_context(project="demo")
    assert "## Unclassified (2)" in ctx and "- P-001 · Tema viejo (2026-09-01)" in ctx

    salida = srv.classify_pending(project="demo", id="P-001", kind="actionable", next="Resolver hoy")
    assert salida.startswith("P-001 → actionable · commit "), salida
    meta, cuerpo = srv._leer_registro(p1)
    assert meta["kind"] == "actionable" and meta["next"] == "Resolver hoy"
    assert f"## Classification ({dt.date.today().isoformat()})" in cuerpo and "unclassified" in cuerpo

    assert "P-002 → closed" in srv.close_pending(project="demo", id="P-002", resolution="ya resuelto")


def test_project_instructions_explica_clases_y_classify_pending(srv, proyecto):
    salida = srv.project_instructions(project="demo")
    linea = next(l for l in salida.splitlines() if "add_pending" in l)
    for palabra in ("actionable", "waiting", "incubated", "classify_pending", "close_pending"):
        assert palabra in linea, linea


def test_docstrings_pendientes_explican_clases_sin_adr(srv):
    import asyncio
    import re
    herramientas = {t.name: t.description for t in asyncio.run(srv.mcp.list_tools())}
    assert "classify_pending" in herramientas
    for nombre in ("add_pending", "classify_pending"):
        desc = herramientas[nombre]
        for palabra in ("actionable", "waiting", "incubated", "next", "review: YYYY-MM-DD"):
            assert palabra in desc, (nombre, palabra, desc)
        assert not re.search(r"ADR[- ]?\d{3}|\b[TtPp]-\d+\b", desc), (nombre, desc)
