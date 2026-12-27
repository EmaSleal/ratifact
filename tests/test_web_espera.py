"""`ratifact web`: "Tasks in review" shows since when each task waits for review (start of its current in_review
stretch in the memory's git history), or "no data" when the history cannot tell."""
from __future__ import annotations

import pytest

from ratifact import flujo_historial, panel_datos
from ratifact.panel_datos import Fila
from web_comun import _agregar_proyecto, _commit, _memoria_v2, _pedir, _registro, hoy, puerto, sano  # noqa: F401

TAREA = {"id": "T-005", "title": "Espera", "date": "2026-11-20"}


def _tarea(mem, estado: str, cuerpo: str = "") -> None:
    ruta = _registro(mem, "tasks", "T-005-espera.md", {**TAREA, "status": estado})
    if cuerpo:
        ruta.write_text(ruta.read_text(encoding="utf-8") + cuerpo, encoding="utf-8")


def _historia(mem, pasos: list[tuple[str, str]]) -> None:
    for i, (estado, dia) in enumerate(pasos):
        _tarea(mem, estado, f"\nrevision {i}\n")
        _commit(mem, f"{dia}T12:00:00+00:00", f"T-005 {estado}")


def _fila_t005(hoy) -> Fila:
    return next(f for f in panel_datos.bandeja(hoy).tareas if f.id == "T-005")


def test_entrega_simple(sano, hoy):
    _historia(sano, [("todo", "2026-12-01"), ("in_progress", "2026-12-05"), ("in_review", "2026-12-10")])
    assert _fila_t005(hoy) == Fila("sano", "T-005", "Espera", "2026-12-10 · 9 days")


def test_devuelta_y_reenviada_cuenta_el_ultimo_reenvio(sano, hoy):
    _historia(sano, [("in_progress", "2026-12-01"), ("in_review", "2026-12-05"), ("changes_requested", "2026-12-07"),
                     ("in_progress", "2026-12-08"), ("in_review", "2026-12-15")])
    assert _fila_t005(hoy) == Fila("sano", "T-005", "Espera", "2026-12-15 · 4 days")


def test_dos_commits_seguidos_en_review_cuenta_el_primero(sano, hoy):
    _historia(sano, [("in_progress", "2026-12-01"), ("in_review", "2026-12-10"), ("in_review", "2026-12-12")])
    assert _fila_t005(hoy) == Fila("sano", "T-005", "Espera", "2026-12-10 · 9 days")


def test_un_dia_en_singular_y_hoy_cero(sano, hoy):
    _historia(sano, [("in_review", "2026-12-18")])
    assert _fila_t005(hoy).fecha == "2026-12-18 · 1 day"
    _historia(sano, [("in_progress", "2026-12-19"), ("in_review", "2026-12-19")])
    assert _fila_t005(hoy).fecha == "2026-12-19 · 0 days"


def test_sin_commit_del_estado_actual_no_data(sano, hoy):
    """On disk in review, but the history only knows it in progress: the history cannot tell."""
    _historia(sano, [("in_progress", "2026-12-01")])
    _tarea(sano, "in_review")
    assert _fila_t005(hoy).fecha == "no data"


def test_sin_git_no_data_y_las_otras_tablas_conservan_su_fecha(entorno, srv, hoy):
    mem = _memoria_v2(entorno["base"] / ".ratifact" / "sin_git")
    _tarea(mem, "in_review")
    _registro(mem, "decisions", "ADR-001-p.md", {"id": "ADR-001", "title": "P", "status": "proposed",
                                                 "date": "2026-12-01"})
    _registro(mem, "pending", "P-001-v.md", {"id": "P-001", "title": "V", "status": "open", "date": "2026-11-01",
                                             "kind": "waiting", "review": "2026-12-18"})
    _agregar_proyecto(entorno, "sin_git", entorno["base"] / "no-existe", mem)
    b = panel_datos.bandeja(hoy)
    assert b.tareas == [Fila("sin_git", "T-005", "Espera", "no data")]
    assert b.decisiones == [Fila("sin_git", "ADR-001", "P", "2026-12-01")]
    assert b.pendientes == [Fila("sin_git", "P-001", "V", "2026-12-18")]


def test_git_roto_no_data_sin_error(sano, hoy):
    _historia(sano, [("in_review", "2026-12-10")])
    (sano / ".git" / "HEAD").write_text("basura\n", encoding="utf-8")
    assert _fila_t005(hoy).fecha == "no data"


@pytest.mark.parametrize("error", [OSError, ValueError, IndexError])
def test_lectura_del_historial_que_falla_no_data(sano, hoy, monkeypatch, error):
    _historia(sano, [("in_review", "2026-12-10")])

    def falla(*a, **k):
        raise error("x")
    monkeypatch.setattr(flujo_historial, "_historial_git", falla)
    assert _fila_t005(hoy).fecha == "no data"


def test_historial_solo_se_consulta_con_tareas_en_review(sano, hoy, monkeypatch):
    (sano / "tasks" / "T-001-revision.md").unlink()
    llamadas = []
    monkeypatch.setattr(flujo_historial, "_historial_git", lambda mem: llamadas.append(mem))
    panel_datos.bandeja(hoy)
    assert llamadas == []


def test_pagina_muestra_la_espera(sano, hoy, puerto):
    _historia(sano, [("in_progress", "2026-12-01"), ("in_review", "2026-12-10")])
    cuerpo = _pedir(puerto)[2]
    assert ('<td class="id"><a href="/p/sano/T-005">T-005</a></td><td>Espera</td>'
            '<td class="fecha">2026-12-10 · 9 days</td>') in cuerpo
    assert ('<td class="id"><a href="/p/sano/T-001">T-001</a></td><td>Tarea en revisión</td>'   # in every commit
            '<td class="fecha">2026-12-01 · 18 days</td>') in cuerpo
    assert "2026-11-20" not in cuerpo and "2026-12-02" not in cuerpo
