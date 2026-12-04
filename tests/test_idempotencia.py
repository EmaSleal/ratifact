"""Idempotencia de las tools de creación (ADR-019): reintentar una llamada perdida en el cliente (p. ej.
Claude Desktop, timeout de 120s) nunca debe duplicar un ADR, un pendiente o una tarea con el mismo título,
dentro de una ventana de tiempo. Sin idempotency key del cliente (fuera de alcance v1)."""
import datetime as dt
import json
from pathlib import Path

from conftest import log_git
from ratifact import registros


# ───────────────────────── propose_decision ─────────────────────────

def test_decision_duplicada_no_crea_archivo_ni_commit(srv, proyecto):
    r1 = srv.propose_decision(project="demo", title="Usar Godot", decision="Godot 4", rationale="2D nativo")
    assert "ADR-001 recorded as proposed" in r1
    historial_antes = log_git(proyecto["mem"])
    archivos_antes = sorted((proyecto["mem"] / "decisions").glob("ADR-*.md"))

    r2 = srv.propose_decision(project="demo", title="Usar Godot", decision="Godot 4", rationale="2D nativo")

    assert "ADR-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert sorted((proyecto["mem"] / "decisions").glob("ADR-*.md")) == archivos_antes   # ningún archivo nuevo
    assert not (proyecto["mem"] / "decisions" / "ADR-002").exists()
    assert log_git(proyecto["mem"]) == historial_antes   # ningún commit nuevo (criterio 5)


# ───────────────────────── add_pending ─────────────────────────

def test_pendiente_duplicado_no_crea_nada_y_devuelve_el_id_existente(srv, proyecto):
    r1 = srv.add_pending(project="demo", topic="Parry", context="Sin decidir", kind="actionable", next="Decidir")
    assert "P-001 recorded" in r1
    historial_antes = log_git(proyecto["mem"])

    r2 = srv.add_pending(project="demo", topic="Parry", context="Otro contexto, da igual", kind="actionable", next="Decidir")

    assert "P-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert len(list((proyecto["mem"] / "pending").glob("P-*.md"))) == 1
    assert log_git(proyecto["mem"]) == historial_antes


# ───────────────────────── create_task ─────────────────────────

def test_tarea_duplicada_no_crea_nada_y_devuelve_el_id_existente(srv, proyecto):
    r1 = srv.create_task(project="demo", title="Ranuras de forma", goal="Dos ranuras",
                              acceptance_criteria="- pruebas verdes")
    assert "T-001 created" in r1
    historial_antes = log_git(proyecto["mem"])

    r2 = srv.create_task(project="demo", title="Ranuras de forma", goal="otro objetivo",
                              acceptance_criteria="- otros criterios")

    assert "T-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert len(list((proyecto["mem"] / "tasks").glob("T-*.md"))) == 1
    assert log_git(proyecto["mem"]) == historial_antes


# ───────────────────────── normalización del título (criterio 3) ─────────────────────────

def test_normalizacion_case_insensitive_trim_y_espacios_colapsados(srv, proyecto):
    srv.add_pending(project="demo", topic="  Revisar   Parry ", context="c", kind="actionable", next="Revisar")
    r2 = srv.add_pending(project="demo", topic="revisar parry", context="c2", kind="actionable", next="Revisar")
    assert "P-001" in r2 and srv.MARCA_DUPLICADO in r2
    assert len(list((proyecto["mem"] / "pending").glob("P-*.md"))) == 1


def test_titulos_realmente_distintos_no_son_duplicados(srv, proyecto):
    srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Revisar")
    r2 = srv.add_pending(project="demo", topic="Parry extendido", context="c", kind="actionable", next="Revisar")
    assert "P-002 recorded" in r2
    assert len(list((proyecto["mem"] / "pending").glob("P-*.md"))) == 2


def test_tipos_distintos_nunca_coinciden_entre_si(srv, proyecto):
    """Un ADR y una tarea con el mismo título textual no son duplicados entre sí (carpetas/prefijos distintos)."""
    r_adr = srv.propose_decision(project="demo", title="Mismo título", decision="d", rationale="j")
    r_pend = srv.add_pending(project="demo", topic="Mismo título", context="c", kind="actionable", next="Revisar")
    r_tarea = srv.create_task(project="demo", title="Mismo título", goal="o", acceptance_criteria="c")

    assert "ADR-001 recorded" in r_adr
    assert "P-001 recorded" in r_pend
    assert "T-001 created" in r_tarea
    for r in (r_adr, r_pend, r_tarea):
        assert srv.MARCA_DUPLICADO not in r


# ───────────────────────── ventana de tiempo (criterio 4) ─────────────────────────

def test_fuera_de_la_ventana_se_crea_normalmente(srv, proyecto, monkeypatch):
    t0 = dt.datetime(2026, 1, 1, 12, 0, 0)
    monkeypatch.setattr(registros, "_ahora", lambda: t0)
    r1 = srv.propose_decision(project="demo", title="Usar Godot", decision="d", rationale="j")
    assert "ADR-001 recorded" in r1

    despues = t0 + dt.timedelta(minutes=srv.VENTANA_IDEMPOTENCIA_MINUTOS + 1)
    monkeypatch.setattr(registros, "_ahora", lambda: despues)
    r2 = srv.propose_decision(project="demo", title="Usar Godot", decision="d", rationale="j")

    assert "ADR-002 recorded" in r2
    assert srv.MARCA_DUPLICADO not in r2
    assert len(list((proyecto["mem"] / "decisions").glob("ADR-*.md"))) == 2


def test_dentro_de_la_ventana_justo_en_el_limite_se_considera_duplicado(srv, proyecto, monkeypatch):
    t0 = dt.datetime(2026, 1, 1, 12, 0, 0)
    monkeypatch.setattr(registros, "_ahora", lambda: t0)
    srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Revisar")

    casi = t0 + dt.timedelta(minutes=srv.VENTANA_IDEMPOTENCIA_MINUTOS - 1)
    monkeypatch.setattr(registros, "_ahora", lambda: casi)
    r2 = srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Revisar")
    assert srv.MARCA_DUPLICADO in r2


# ───────────────────────── telemetría (criterio 6) ─────────────────────────

def test_tarea_duplicada_incluye_comando_tarea(srv, proyecto):
    r1 = srv.create_task(project="demo", title="Ranuras de forma", goal="Dos ranuras",
                              acceptance_criteria="- pruebas verdes")
    assert "T-001 created" in r1

    r2 = srv.create_task(project="demo", title="Ranuras de forma", goal="otro objetivo",
                              acceptance_criteria="- otros criterios")

    assert srv.MARCA_DUPLICADO in r2
    assert "Run it with: /run-task T-001" in r2


# ───────── un registro que ya cambió de estado (humano intervino) nunca es duplicado ─────────

def test_decision_descartada_y_registrada_de_nuevo_crea_un_adr_nuevo(srv, proyecto):
    r1 = srv.propose_decision(project="demo", title="Usar X", decision="v1", rationale="j")
    assert "ADR-001 recorded" in r1
    historial_antes = log_git(proyecto["mem"])

    srv.reject_decision(project="demo", id="ADR-001", reason="el usuario pidió otra versión")

    r3 = srv.propose_decision(project="demo", title="Usar X", decision="v2 corregida", rationale="j2")

    assert "ADR-002 recorded" in r3
    assert srv.MARCA_DUPLICADO not in r3
    assert (proyecto["mem"] / "decisions" / "ADR-002-usar-x.md").exists()
    historial_despues = log_git(proyecto["mem"])
    assert len(historial_despues) == len(historial_antes) + 2   # descartar + registrar de nuevo
    assert any("ADR-002" in linea for linea in historial_despues)


def test_pendiente_cerrado_y_registrado_de_nuevo_crea_un_pendiente_nuevo(srv, proyecto):
    r1 = srv.add_pending(project="demo", topic="Parry", context="Sin decidir", kind="actionable", next="Decidir")
    assert "P-001 recorded" in r1
    historial_antes = log_git(proyecto["mem"])

    srv.close_pending(project="demo", id="P-001", resolution="se decidió en ADR-001")

    r3 = srv.add_pending(project="demo", topic="Parry", context="Sin decidir, de nuevo", kind="actionable", next="Decidir")

    assert "P-002 recorded" in r3
    assert srv.MARCA_DUPLICADO not in r3
    assert (proyecto["mem"] / "pending" / "P-002-parry.md").exists()
    historial_despues = log_git(proyecto["mem"])
    assert len(historial_despues) == len(historial_antes) + 2   # cerrar + registrar de nuevo
    assert any("P-002" in linea for linea in historial_despues)


def test_tarea_cambiada_de_estado_y_registrada_de_nuevo_crea_una_tarea_nueva(srv, proyecto):
    r1 = srv.create_task(project="demo", title="Ranuras de forma", goal="Dos ranuras",
                              acceptance_criteria="- pruebas verdes")
    assert "T-001 created" in r1
    historial_antes = log_git(proyecto["mem"])

    srv.update_task(project="demo", id="T-001", status="en_curso")

    r3 = srv.create_task(project="demo", title="Ranuras de forma", goal="Dos ranuras, de nuevo",
                              acceptance_criteria="- pruebas verdes")

    assert "T-002 created" in r3
    assert srv.MARCA_DUPLICADO not in r3
    assert (proyecto["mem"] / "tasks" / "T-002-ranuras-de-forma.md").exists()
    historial_despues = log_git(proyecto["mem"])
    assert len(historial_despues) == len(historial_antes) + 2   # update_task + registrar de nuevo
    assert any("T-002" in linea for linea in historial_despues)


def test_telemetria_marca_duplicado_sin_error(srv, proyecto, entorno):
    srv.propose_decision(project="demo", title="Usar Godot", decision="d", rationale="j")
    srv.propose_decision(project="demo", title="usar   godot", decision="d", rationale="j")

    filas = [json.loads(l) for l in Path(entorno["env"]["MEMORIA_PROYECTOS_LOG"]).read_text().splitlines()]
    propias = [f for f in filas if f["herramienta"] == "propose_decision"]
    assert len(propias) == 2
    assert propias[0]["duplicado"] is False and propias[0]["error"] is False
    assert propias[1]["duplicado"] is True and propias[1]["error"] is False


def test_analizar_uso_reporta_duplicados(srv, proyecto, entorno, monkeypatch, capsys):
    srv.add_pending(project="demo", topic="Parry", context="c", kind="actionable", next="Revisar")
    srv.add_pending(project="demo", topic="parry", context="c", kind="actionable", next="Revisar")
    srv.create_task(project="demo", title="T", goal="o", acceptance_criteria="c")

    import sys
    import analizar_uso
    importlib_reload = __import__("importlib").reload
    importlib_reload(analizar_uso)
    monkeypatch.setattr(sys, "argv", ["analizar_uso.py"])   # MEMORIA_PROYECTOS_LOG ya apunta al log de la prueba

    analizar_uso.main()

    salida = capsys.readouterr().out
    assert "Idempotent creations" in salida
    assert "duplicates detected" in salida
    assert "1" in salida.split("duplicates detected")[1].split("\n")[0]
