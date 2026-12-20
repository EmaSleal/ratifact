"""`ratifact web` home page and /tasks: one read of the records per request, and the same "not read" warnings."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from web_comun import (AVISOS_ESPERADOS, _pedir, _proyecto_git, _registro, con_problemas, hoy, puerto,  # noqa: F401
                       sano)

CARPETAS = {"ADR": "decisions", "OBJ": "objectives", "P": "pending", "T": "tasks"}


def _con_registro_ilegible(entorno, prefijo: str) -> Path:
    """Project 'roto': git history of its own, a healthy record and one that is not valid UTF-8 of the given kind."""
    mem = _proyecto_git(entorno, "roto")
    _registro(mem, CARPETAS[prefijo], f"{prefijo}-001-buena.md",
              {"id": f"{prefijo}-001", "title": "Buena", "status": "open"})
    (mem / CARPETAS[prefijo] / f"{prefijo}-002-mala.md").write_bytes(b"---\ntitle: \xff\xfe\n---\n")
    return mem


@pytest.mark.parametrize("prefijo", ["ADR", "OBJ", "P", "T"])
def test_registro_ilegible_de_cualquier_tipo_deja_el_proyecto_no_leido(sano, entorno, puerto, prefijo):
    _con_registro_ilegible(entorno, prefijo)
    motivo = f"a record is not valid UTF-8 ({CARPETAS[prefijo]}/{prefijo}-002-mala.md); its records are not shown"
    aviso = f'<li><strong><a href="/p/roto">roto</a></strong>: {motivo}</li>'
    inicio = _pedir(puerto)[2]
    assert "1 of 2 projects read." in inicio
    assert "<h2>Projects not read (1)</h2>" in inicio and aviso in inicio
    assert "<h2>Projects (2)</h2>" in inicio and '<td><a href="/p/roto">roto</a></td>' in inicio
    assert "<h2>Next actions (1)</h2>" in inicio     # the healthy project's own item still shows
    tareas = _pedir(puerto, ruta="/tasks")[2]
    assert "<h2>Projects not read (1)</h2>" in tareas and aviso in tareas


def test_cada_archivo_se_lee_una_sola_vez_por_peticion_de_la_pagina_principal(sano, monkeypatch, hoy):
    from ratifact import panel_servidor
    lecturas: list[str] = []
    original = Path.read_text

    def contar(self, *a, **k):
        lecturas.append(str(self))
        return original(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", contar)
    assert panel_servidor._despachar("/") is not None
    registros_sano = [p for p in lecturas if p.startswith(str(sano)) and Path(p).name.startswith(
        ("ADR-", "OBJ-", "T-", "P-"))]
    assert registros_sano and all(registros_sano.count(p) == 1 for p in registros_sano)


def test_avisos_iguales_en_la_pagina_principal_y_en_tasks(con_problemas, puerto):
    patron = re.compile(r"<h2>Projects not read \(\d+\)</h2>\n<ul>\n(.*?)</ul>", re.S)
    avisos_inicio = patron.search(_pedir(puerto)[2]).group(1)
    avisos_tasks = patron.search(_pedir(puerto, ruta="/tasks")[2]).group(1)
    assert avisos_inicio == avisos_tasks
    assert avisos_inicio.count("<li>") == len(AVISOS_ESPERADOS)
