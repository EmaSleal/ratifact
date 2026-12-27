"""`ratifact web` /flow view: periods (7/30/90, 30 default, 404 otherwise), exact parity with `ratifact report`
using the shared calculation and unit/rounding rules, rework with base and note, no good/bad colours, INDEX commit
count in history order, empty projects, escaping, HTTP rules and zero disk writes."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from ratifact import flujo_cifras, informe_flujo, panel_flujo, panel_historial, panel_html, registros
from test_informe_flujo import AHORA, _commit_tarea, _crear_memoria_sintetica
from test_textos_sin_adr import sin_citas
from test_web_seguridad import NO_ENCONTRADO, SIN_ACTIVO, _solo_marcado_propio
from web_comun import (CSP, _agregar_proyecto, _commit, _foto, _memoria_v2, _pedir, _proyecto_git, _registro,  # noqa: F401
                       hoy, puerto, sano)


@pytest.fixture(autouse=True)
def _limpiar():
    panel_historial.limpiar_cache()
    yield
    panel_historial.limpiar_cache()


def _bloque(cuerpo: str, proyecto: str) -> str:
    m = re.search(
        rf'<section class="flujo-proyecto" id="[^"]+">\n<h2><a href="/p/[^"]*">{re.escape(proyecto)}</a>.*?</section>',
        cuerpo, re.S)
    assert m, f"missing block for {proyecto}"
    return m.group(0)


def _setup_paridad(entorno, monkeypatch) -> dict[str, Path]:
    """Three v2 projects with varied durations (hours, >48h days, ongoing, rework, no-data, old) at fixed AHORA."""
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    base = entorno["base"] / ".ratifact"

    alpha = _crear_memoria_sintetica(base / "alpha")
    (alpha / "schema.json").write_text('{"version": 2, "content_language": "en"}\n', encoding="utf-8")

    beta = _memoria_v2(base / "beta")
    import subprocess
    subprocess.run(["git", "-C", str(beta), "init", "-q", "-b", "main"], check=True)
    # T-001 in beta: todo 72h (3.0 d) -> in_progress 48h -> in_review 96h (4.0 d) -> merged (within 30d, outside 7d)
    _commit_tarea(beta, "tasks/T-001-larga.md", "todo", "2026-05-15T00:00:00Z")
    _commit_tarea(beta, "tasks/T-001-larga.md", "in_progress", "2026-05-18T00:00:00Z")
    _commit_tarea(beta, "tasks/T-001-larga.md", "in_review", "2026-05-20T00:00:00Z")
    _commit_tarea(beta, "tasks/T-001-larga.md", "merged", "2026-05-24T00:00:00Z")
    # T-002 in beta: within 90d only (outside 30d), with rework
    _commit_tarea(beta, "tasks/T-002-vieja.md", "todo", "2026-04-01T00:00:00Z")
    _commit_tarea(beta, "tasks/T-002-vieja.md", "changes_requested", "2026-04-02T00:00:00Z")
    _commit_tarea(beta, "tasks/T-002-vieja.md", "merged", "2026-04-03T12:00:00Z")
    # T-003 in beta: ongoing in_review started within 7d
    _commit_tarea(beta, "tasks/T-003-activa.md", "todo", "2026-06-08T00:00:00Z")
    _commit_tarea(beta, "tasks/T-003-activa.md", "in_review", "2026-06-09T12:00:00Z")

    gamma = _memoria_v2(base / "gamma")
    subprocess.run(["git", "-C", str(gamma), "init", "-q", "-b", "main"], check=True)
    # Only 1-commit task (no data, in_progress WIP)
    _commit_tarea(gamma, "tasks/T-001-sola.md", "in_progress", "2026-06-09T00:00:00Z")

    proyectos = {"alpha": alpha, "beta": beta, "gamma": gamma}
    for nombre, mem in proyectos.items():
        _agregar_proyecto(entorno, nombre, entorno["base"] / "no-existe", mem)
    return proyectos


def _extraer_de_report(lineas: list[str]) -> dict[str, dict]:
    """Parse every figure printed by `informe_flujo.seccion` per project."""
    datos: dict[str, dict] = {}
    actual = None
    for linea in lineas:
        if m := re.match(r"^  (\S+): (\d+) measured tasks? · no data: (\d+)$", linea):
            actual = m.group(1)
            datos[actual] = {"medidas": int(m.group(2)), "sin_datos": int(m.group(3)),
                             "estados": {}, "mayor": None, "retrabajo": "", "wip": ""}
        elif actual and (m := re.match(r"^    (\w+)\s+(.+)$", linea)):
            est, resto = m.group(1), m.group(2)
            if est in flujo_cifras.ESTADOS_FLUJO:
                mayor = "← longest wait" in resto
                if mayor:
                    datos[actual]["mayor"] = est
                resto = resto.split("  ←")[0].strip()
                if resto.startswith("—"):
                    datos[actual]["estados"][est] = ("—", "—", "0 tasks")
                else:
                    em = re.match(r"^median ([\d.]+ [hd]) · mean ([\d.]+ [hd]) · (.+)$", resto)
                    assert em, resto
                    datos[actual]["estados"][est] = (em.group(1), em.group(2), em.group(3))
        elif actual and linea.startswith("    rework: "):
            datos[actual]["retrabajo"] = linea.split("rework: ", 1)[1].strip()
        elif actual and linea.startswith("    WIP: "):
            datos[actual]["wip"] = linea.split("WIP: ", 1)[1].strip()
    return datos


def _extraer_de_pagina(cuerpo: str, proyecto: str) -> dict:
    """Parse every figure shown for `proyecto` in `/flow` HTML."""
    b = _bloque(cuerpo, proyecto)
    m_head = re.search(r'<p class="flujo-meta">(\d+) measured tasks? &middot; no data: (\d+)</p>', b)
    estados = {}
    mayor = None
    for tr in re.findall(r"<tr><td>(.*?)</td><td class=\"fecha\"><span class=\"flujo-etq\">Median: </span>(.*?)</td>"
                         r"<td class=\"fecha\"><span class=\"flujo-etq\">Mean: </span>(.*?)</td>"
                         r"<td>(.*?)</td></tr>", b):
        est_celda, med, prom, cuenta = tr
        est = est_celda.split(" ", 1)[0]
        if "longest wait" in est_celda:
            mayor = est
        estados[est] = (med, prom, cuenta)
    retrabajo = re.search(r"<p><strong>Rework:</strong> (.*?)</p>", b).group(1)
    wip = re.search(r"<p><strong>WIP:</strong> (.*?)</p>", b).group(1).replace(" &middot; ", " · ")
    return {"medidas": int(m_head.group(1)) if m_head else 0,
            "sin_datos": int(m_head.group(2)) if m_head else 0,
            "estados": estados, "mayor": mayor, "retrabajo": retrabajo, "wip": wip}


# ───────────────────────── criterion 1: route & periods ─────────────────────────

def test_periodos_por_defecto_enlaces_y_404(entorno, srv, puerto):
    _proyecto_git(entorno, "uno", "2026-12-10T12:00:00+00:00")
    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    assert '<a href="/flow?days=30" aria-current="page">30 days</a>' in cuerpo
    assert '<a href="/flow?days=7">7 days</a>' in cuerpo and '<a href="/flow?days=90">90 days</a>' in cuerpo
    for d in (7, 30, 90):
        st, _, html = _pedir(puerto, ruta=f"/flow?days={d}")
        assert st == 200
        assert f'<a href="/flow?days={d}" aria-current="page">{d} days</a>' in html
        assert html.count('aria-current="page"') == 2     # sidebar "Flow" + active period
    for mala in ("/flow?days=14", "/flow?days=0", "/flow?days=-7", "/flow?days=", "/flow?days=abc",
                 "/flow?days=07", "/flow?days=30&days=7", "/flow?days=%ff", "/flow/", "/flow/7",
                 "/flow?days=%3Cscript%3E"):
        st, _, html = _pedir(puerto, ruta=mala)
        assert st == 404 and html == NO_ENCONTRADO, mala


# ───────────────────────── criteria 2 & 3: parity with report ─────────────────────────

@pytest.mark.parametrize("dias", [7, 30, 90])
def test_paridad_exacta_con_report_en_los_tres_periodos(entorno, srv, puerto, monkeypatch, dias):
    proyectos = _setup_paridad(entorno, monkeypatch)
    desde = AHORA - dt.timedelta(days=dias)
    report = _extraer_de_report(informe_flujo.seccion(desde, None, ahora=AHORA))
    estado, _, cuerpo = _pedir(puerto, ruta=f"/flow?days={dias}")
    assert estado == 200
    for nombre in proyectos:
        assert nombre in report
        pag = _extraer_de_pagina(cuerpo, nombre)
        rep = report[nombre]
        assert (pag["medidas"], pag["sin_datos"], pag["estados"], pag["mayor"], pag["wip"]) == (
            rep["medidas"], rep["sin_datos"], rep["estados"], rep["mayor"], rep["wip"]), (dias, nombre)
        esperado_ret = "no data" if rep["retrabajo"] == "—" else rep["retrabajo"]
        assert pag["retrabajo"] == esperado_ret, (dias, nombre)


def test_regla_de_unidad_y_redondeo_compartida():
    assert informe_flujo.formatear_tiempos is flujo_cifras.formatear_tiempos
    assert informe_flujo.formatear_retrabajo is flujo_cifras.formatear_retrabajo
    from ratifact import panel_html_flujo
    assert panel_html_flujo.formatear_tiempos is flujo_cifras.formatear_tiempos
    assert panel_html_flujo.formatear_retrabajo is flujo_cifras.formatear_retrabajo


# ───────────────────────── criteria 4 & 5: rework, note, no good/bad colors ─────────────────────────

def test_retrabajo_con_base_sin_datos_nota_y_sin_colores_bueno_malo(entorno, srv, puerto, monkeypatch):
    _setup_paridad(entorno, monkeypatch)
    _, _, cuerpo = _pedir(puerto, ruta="/flow?days=30")
    assert "<p><strong>Rework:</strong> 1 of 4, 25 %</p>" in _bloque(cuerpo, "alpha")
    assert "<p><strong>Rework:</strong> 0 of 2, 0 %</p>" in _bloque(cuerpo, "beta")
    gamma = _bloque(cuerpo, "gamma")
    assert "<p><strong>Rework:</strong> no data</p>" in gamma and "0 %" not in gamma
    nota = re.search(r'<p class="flujo-nota">(.*?)</p>', cuerpo, re.S).group(1)
    assert "rework depends on task size" in nota.lower() and "informative" in nota.lower()
    for nombre in ("alpha", "beta", "gamma"):
        b = _bloque(cuerpo, nombre)
        assert not re.search(r'class="(?:rojo|naranja|vencido|noleido)"', b)
    assert sin_citas(cuerpo) == []


# ───────────────────────── criterion 6: INDEX commits in history order ─────────────────────────

def test_index_cuenta_por_orden_de_historial_y_nunca_guardado(entorno, srv, puerto):
    # Project 1: INDEX committed with LATER date, then task & decision committed with EARLIER dates -> count is 2
    p1 = _proyecto_git(entorno, "historia")
    (p1 / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    _commit(p1, "2026-12-20T12:00:00+00:00", "update index")
    _registro(p1, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})
    _commit(p1, "2026-12-01T12:00:00+00:00", "older date task")
    _registro(p1, "pending", "P-001-x.md", {"id": "P-001", "title": "X", "status": "open"})
    _commit(p1, "2026-12-22T12:00:00+00:00", "pending does not count")
    _registro(p1, "decisions", "ADR-001-d.md", {"id": "ADR-001", "title": "D", "status": "proposed"})
    _registro(p1, "tasks", "T-002-b.md", {"id": "T-002", "title": "B", "status": "todo"})
    _commit(p1, "2026-12-05T12:00:00+00:00", "both in one commit counts as 1")

    # Project 2: task committed with LATER date, then INDEX updated with EARLIER date -> count is 0
    p2 = _proyecto_git(entorno, "al_dia")
    _registro(p2, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})
    _commit(p2, "2026-12-25T12:00:00+00:00", "task first")
    (p2 / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    _commit(p2, "2026-12-10T12:00:00+00:00", "index second")

    # Project 3: INDEX.md never committed
    p3 = _proyecto_git(entorno, "sin_index")
    _registro(p3, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})
    _commit(p3, "2026-12-10T12:00:00+00:00", "only task")

    # Project 4: many commits (>10) after INDEX -> still no alarm or warning class
    p4 = _proyecto_git(entorno, "muchos")
    (p4 / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    _commit(p4, "2026-12-01T12:00:00+00:00", "index")
    for i in range(1, 12):
        _registro(p4, "tasks", f"T-{i:03d}-x.md", {"id": f"T-{i:03d}", "title": f"T{i}", "status": "todo"})
        _commit(p4, f"2026-12-{i + 1:02d}T12:00:00+00:00", f"task {i}")

    _, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert "<p><strong>INDEX.md:</strong> 2 task/decision commits since last update</p>" in _bloque(cuerpo, "historia")
    assert "<p><strong>INDEX.md:</strong> 0 task/decision commits since last update</p>" in _bloque(cuerpo, "al_dia")
    assert "<p><strong>INDEX.md:</strong> never committed</p>" in _bloque(cuerpo, "sin_index")
    b4 = _bloque(cuerpo, "muchos")
    assert "<p><strong>INDEX.md:</strong> 11 task/decision commits since last update</p>" in b4
    assert "⚠" not in b4 and "noleido" not in b4 and "vencido" not in b4


# ───────────────────────── criterion 8: empty or out-of-period projects ─────────────────────────

def test_proyecto_sin_tareas_y_sin_tareas_en_el_periodo_aparecen(entorno, srv, puerto, monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    _proyecto_git(entorno, "vacio", "2026-06-01T12:00:00+00:00", "init")
    viejo = _proyecto_git(entorno, "antiguo")
    _commit_tarea(viejo, "tasks/T-001-vieja.md", "todo", "2026-01-01T00:00:00Z")
    _commit_tarea(viejo, "tasks/T-001-vieja.md", "merged", "2026-01-02T00:00:00Z")
    _, _, cuerpo = _pedir(puerto, ruta="/flow?days=7")
    b_vacio = _bloque(cuerpo, "vacio")
    assert '<p class="vacio">No tasks.</p>' in b_vacio and "0 %" not in b_vacio
    b_viejo = _bloque(cuerpo, "antiguo")
    assert '<p class="vacio">No tasks in the last 7 days.</p>' in b_viejo
    assert "<p><strong>Rework:</strong> no data</p>" in b_viejo and "0 %" not in b_viejo


# ───────────────────────── criteria 13 & 15: HTTP rules, escaping, no disk writes ─────────────────────────

def test_reglas_http_escapado_y_sin_escrituras_en_disco(entorno, srv, puerto, monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    mem = _proyecto_git(entorno, '<b>a&"b\'</b>')
    _commit_tarea(mem, "tasks/T-001-x.md", "todo", "2026-06-09T00:00:00Z")
    _commit_tarea(mem, "tasks/T-001-x.md", "merged", "2026-06-09T04:00:00Z")
    antes = _foto(entorno["tmp"])

    estado, cab, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200 and cab["content-security-policy"] == [CSP]
    assert cab["content-type"] == ["text/html; charset=utf-8"]
    assert not [k for k in cab if k.startswith("access-control-")]
    assert not SIN_ACTIVO.search(cuerpo)
    _solo_marcado_propio(cuerpo)
    assert "&lt;b&gt;a&amp;&quot;b&#x27;&lt;/b&gt;" in cuerpo and "<b>" not in cuerpo
    assert 'href="/p/%3Cb%3Ea%26%22b%27%3C%2Fb%3E"' in cuerpo

    st_head, cab_head, cuerpo_head = _pedir(puerto, "HEAD", ruta="/flow")
    assert st_head == 200 and cuerpo_head == "" and int(cab_head["content-length"][0]) > 0
    for metodo in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        st, c, b = _pedir(puerto, metodo, ruta="/flow")
        assert st == 405 and c["allow"] == ["GET, HEAD"] and "Rework" not in b
    assert _pedir(puerto, ruta="/flow", host="evil.example:80")[0] == 403
    assert _pedir(puerto, ruta="/flow?days=7")[0] == 200
    assert _pedir(puerto, ruta="/flow?days=90")[0] == 200
    assert _foto(entorno["tmp"]) == antes


@pytest.mark.parametrize("contenido", [None, "{roto"])
def test_config_ausente_o_invalida_en_flow(entorno, srv, puerto, contenido):
    if contenido is not None:
        Path(entorno["env"]["RATIFACT_CONFIG"]).write_text(contenido, encoding="utf-8")
    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200 and '<p class="avisos">' in cuerpo and "<nav" not in cuerpo and "Traceback" not in cuerpo
