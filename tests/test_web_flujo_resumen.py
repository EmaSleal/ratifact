"""Summary table at the top of `/flow` (criteria 22–25): placement, columns, alphabetical project order matching the
detail blocks, exact parity with block figures across all three periods, unread/empty/no-period/no-wait states
(never zeros for missing data), no good/bad colours, and collision-free anchors for special characters."""
from __future__ import annotations

from html import unescape
import re

import pytest

from ratifact import panel_historial, registros
from test_informe_flujo import AHORA, _commit_tarea
from test_web_flujo import _extraer_de_pagina, _setup_paridad
from test_web_seguridad import SIN_ACTIVO, _solo_marcado_propio
from web_comun import (_agregar_proyecto, _memoria_v2, _pedir, _proyecto_git, _registro,  # noqa: F401
                       hoy, puerto, sano)


@pytest.fixture(autouse=True)
def _limpiar():
    panel_historial.limpiar_cache()
    yield
    panel_historial.limpiar_cache()


def _limpiar_celda(html_celda: str) -> str:
    sin_etq = re.sub(r'<span class="flujo-etq">.*?</span>', "", html_celda)
    return unescape(re.sub(r"<[^>]+>", "", sin_etq)).strip()


def _tabla_resumen_html(cuerpo: str) -> str:
    m = re.search(r'<div class="flujo-resumen">\n<table>\n(.*?)</table>\n</div>', cuerpo, re.S)
    assert m, "missing summary table"
    return m.group(1)


def _filas_resumen(cuerpo: str) -> list[dict]:
    tabla = _tabla_resumen_html(cuerpo)
    filas = []
    for tr in re.findall(r"<tr>(.*?)</tr>", tabla, re.S):
        if "<th>" in tr:
            continue
        celdas = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        assert len(celdas) == 5, celdas
        m_link = re.fullmatch(r'<a href="#([^"]+)">(.*?)</a>', celdas[0])
        assert m_link, celdas[0]
        filas.append({
            "ancla": m_link.group(1),
            "proyecto": unescape(m_link.group(2)),
            "medidas": _limpiar_celda(celdas[1]),
            "mayor": _limpiar_celda(celdas[2]),
            "retrabajo": _limpiar_celda(celdas[3]),
            "wip": _limpiar_celda(celdas[4]),
            "html": tr,
        })
    return filas


def _orden_bloques(cuerpo: str) -> list[tuple[str, str]]:
    return [(ancla, unescape(nombre)) for ancla, nombre in
            re.findall(r'<section class="flujo-proyecto" id="([^"]+)">\n<h2><a href="/p/[^"]*">(.*?)</a>', cuerpo)]


# ───────────────────────── criteria 22 & 24: placement, parity across 3 periods, no sorting/colors ─────────────────────────

@pytest.mark.parametrize("dias", [7, 30, 90])
def test_paridad_tabla_resumen_y_bloques_en_los_tres_periodos(entorno, srv, puerto, monkeypatch, dias):
    _setup_paridad(entorno, monkeypatch)
    estado, _, cuerpo = _pedir(puerto, ruta=f"/flow?days={dias}")
    assert estado == 200
    assert (cuerpo.index('<p class="periodos">')
            < cuerpo.index('<div class="flujo-resumen">')
            < cuerpo.index('<section class="flujo-proyecto"'))
    tabla_html = _tabla_resumen_html(cuerpo)
    assert "<tr><th>Project</th><th>Measured</th><th>Longest wait</th><th>Rework</th><th>WIP</th></tr>" in tabla_html

    filas = _filas_resumen(cuerpo)
    bloques = _orden_bloques(cuerpo)
    assert [(f["ancla"], f["proyecto"]) for f in filas] == bloques
    assert [f["proyecto"] for f in filas] == ["alpha", "beta", "gamma"]

    for fila in filas:
        pag = _extraer_de_pagina(cuerpo, fila["proyecto"])
        esperado_med = str(pag["medidas"]) if pag["medidas"] > 0 else "no data"
        assert fila["medidas"] == esperado_med, (dias, fila)
        if pag["mayor"]:
            med_mayor = pag["estados"][pag["mayor"]][0]
            assert fila["mayor"] == f"{pag['mayor']} · {med_mayor}", (dias, fila)
        else:
            assert fila["mayor"] == "—", (dias, fila)
        assert fila["retrabajo"] == pag["retrabajo"], (dias, fila)
        wip_total = sum(int(n) for n in re.findall(r"\b(\d+)\b", pag["wip"]))
        assert fila["wip"] == str(wip_total), (dias, fila)
        assert not re.search(r'class="(?:rojo|naranja|vencido|noleido)"', fila["html"])


def test_orden_alfabetico_sin_ordenar_por_cifras(entorno, srv, puerto, monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    # a_uno: 1 measured; b_tres: 3 measured; c_dos: 2 measured -> must stay alphabetical, never sorted by count
    for nombre, cantidad in (("c_dos", 2), ("a_uno", 1), ("b_tres", 3)):
        mem = _proyecto_git(entorno, nombre)
        for i in range(1, cantidad + 1):
            _commit_tarea(mem, f"tasks/T-{i:03d}-x.md", "todo", f"2026-06-0{i}T00:00:00Z")
            _commit_tarea(mem, f"tasks/T-{i:03d}-x.md", "merged", f"2026-06-0{i}T02:00:00Z")
    _, _, cuerpo = _pedir(puerto, ruta="/flow")
    filas = _filas_resumen(cuerpo)
    assert [(f["proyecto"], f["medidas"]) for f in filas] == [("a_uno", "1"), ("b_tres", "3"), ("c_dos", "2")]
    assert [n for _, n in _orden_bloques(cuerpo)] == ["a_uno", "b_tres", "c_dos"]


# ───────────────────────── criterion 23: unread, no tasks, no tasks in period, no longest wait ─────────────────────────

def test_estados_especiales_en_tabla_resumen_nunca_ceros_por_datos_faltantes(entorno, srv, puerto, monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    # 1. Unreadable (no git repo)
    sin_git = _memoria_v2(entorno["base"] / ".ratifact" / "no_leido")
    _registro(sin_git, "tasks", "T-001-a.md", {"id": "T-001", "title": "A", "status": "todo"})
    _agregar_proyecto(entorno, "no_leido", entorno["base"] / "no-existe", sin_git)
    # 2. No tasks on disk
    _proyecto_git(entorno, "sin_tareas", "2026-06-01T12:00:00+00:00", "init")
    # 3. Tasks on disk, none in last 7 days (still has 1 open WIP task)
    antiguo = _proyecto_git(entorno, "antiguo")
    _commit_tarea(antiguo, "tasks/T-001-v.md", "todo", "2026-01-01T00:00:00Z")
    # 4. Task in period with only 1 commit -> no data (WIP 1, never bare 0 in Measured)
    un_commit = _proyecto_git(entorno, "sin_dato")
    _commit_tarea(un_commit, "tasks/T-001-s.md", "in_progress", "2026-06-09T00:00:00Z")
    # 5. Measured task with 0h in queue (only in_progress has duration -> no longest wait)
    solo_ej = _proyecto_git(entorno, "solo_ejecucion")
    _commit_tarea(solo_ej, "tasks/T-001-e.md", "todo", "2026-06-08T00:00:00Z")
    _commit_tarea(solo_ej, "tasks/T-001-e.md", "in_progress", "2026-06-08T00:00:00Z")
    _commit_tarea(solo_ej, "tasks/T-001-e.md", "merged", "2026-06-08T06:00:00Z")

    estado, _, cuerpo = _pedir(puerto, ruta="/flow?days=7")
    assert estado == 200
    por_nombre = {f["proyecto"]: f for f in _filas_resumen(cuerpo)}

    r_no = por_nombre["no_leido"]
    assert '<span class="noleido">not read</span>' in r_no["html"]
    assert (r_no["medidas"], r_no["mayor"], r_no["retrabajo"], r_no["wip"]) == ("not read", "—", "—", "—")
    assert not re.search(r"\d", r_no["medidas"] + r_no["mayor"] + r_no["retrabajo"] + r_no["wip"])

    r_sin = por_nombre["sin_tareas"]
    assert (r_sin["medidas"], r_sin["mayor"], r_sin["retrabajo"], r_sin["wip"]) == ("No tasks", "—", "no data", "—")

    r_ant = por_nombre["antiguo"]
    assert (r_ant["medidas"], r_ant["mayor"], r_ant["retrabajo"], r_ant["wip"]) == (
        "No tasks in period", "—", "no data", "1")

    r_sd = por_nombre["sin_dato"]
    assert (r_sd["medidas"], r_sd["mayor"], r_sd["retrabajo"], r_sd["wip"]) == ("no data", "—", "no data", "1")

    r_ej = por_nombre["solo_ejecucion"]
    assert (r_ej["medidas"], r_ej["mayor"], r_ej["retrabajo"], r_ej["wip"]) == ("1", "—", "0 of 1, 0 %", "0")


# ───────────────────────── criterion 25: special-character names and unique anchors ─────────────────────────

def test_anclas_con_caracteres_especiales_y_sin_colisiones(entorno, srv, puerto, monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: AHORA)
    nombres = ["a b", "a-b", "café", "cafe", 'x "q" & <tag> \'s\'', "x q tag s", "áéíóú ñ"]
    for i, nombre in enumerate(nombres):
        mem = _memoria_v2(entorno["base"] / ".ratifact" / f"p{i}")
        import subprocess
        subprocess.run(["git", "-C", str(mem), "init", "-q", "-b", "main"], check=True)
        _commit_tarea(mem, "tasks/T-001-a.md", "todo", "2026-06-08T00:00:00Z")
        _commit_tarea(mem, "tasks/T-001-a.md", "merged", "2026-06-08T02:00:00Z")
        _agregar_proyecto(entorno, nombre, entorno["base"] / "no-existe", mem)

    estado, _, cuerpo = _pedir(puerto, ruta="/flow")
    assert estado == 200
    assert not SIN_ACTIVO.search(cuerpo)
    _solo_marcado_propio(cuerpo)
    assert "<tag>" not in cuerpo

    filas = _filas_resumen(cuerpo)
    bloques = _orden_bloques(cuerpo)
    assert len(filas) == len(nombres)
    anclas = [f["ancla"] for f in filas]
    assert len(set(anclas)) == len(nombres)               # zero collisions across all distinct names
    assert all(re.fullmatch(r"p-[0-9a-f]{12}", a) for a in anclas)
    assert [(f["ancla"], f["proyecto"]) for f in filas] == bloques
    assert set(f["proyecto"] for f in filas) == set(nombres)
