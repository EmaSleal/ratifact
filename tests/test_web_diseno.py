"""`ratifact web` home layout: search, warnings, four totals, then the cards in the approved order; overdue reviews say
in words how many days they are overdue; the other pages keep the order of their content."""
from __future__ import annotations

import re

from web_comun import _pedir, con_problemas, hoy, puerto, sano  # noqa: F401


def test_pagina_principal_de_arriba_abajo(con_problemas, puerto):
    cuerpo = _pedir(puerto)[2]
    marcas = ['<form class="buscar"', '<div class="avisos">', '<div class="totales">', '<div class="rejilla">',
              "<h2>Proposed decisions (", "<h2>Tasks in review (", "<h2>Waiting items past their review date (",
              "<h2>Next actions (", "<h2>Active objectives (", "<h2>Projects ("]
    posiciones = [cuerpo.index(m) for m in marcas]
    assert posiciones == sorted(posiciones)
    assert '<section class="tarjeta ancha">\n<h2>Next actions (' in cuerpo
    assert cuerpo.count('<section class="tarjeta">') == 5


def test_cuatro_totales_con_su_texto(sano, puerto):
    cuerpo = _pedir(puerto)[2]
    totales = re.search(r'<div class="totales">\n(.*?)</div>\n<div class="rejilla">', cuerpo, re.S).group(1)
    assert totales == ('<div class="total"><strong>1</strong> Proposed decisions</div>\n'
                       '<div class="total naranja"><strong>1</strong> Tasks in review</div>\n'
                       '<div class="total rojo"><strong>1</strong> Overdue reviews</div>\n'
                       '<div class="total"><strong>1</strong> Next actions</div>\n')


def test_total_en_cero_sin_color(sano, puerto):
    for nombre in ("P-001-vencida.md", "P-002-hoy.md"):
        (sano / "pending" / nombre).unlink()
    (sano / "tasks" / "T-001-revision.md").unlink()
    assert ('<div class="total"><strong>0</strong> Tasks in review</div>\n'
            '<div class="total"><strong>0</strong> Overdue reviews</div>') in _pedir(puerto)[2]


def test_pendiente_vencido_dice_cuantos_dias(sano, puerto):
    (sano / "pending" / "P-001-vencida.md").write_text(
        "---\nid: P-001\ntitle: Espera vencida\nstatus: open\ndate: 2026-11-01\nkind: waiting\nreview: 2026-12-09\n---\n",
        encoding="utf-8")
    assert '2026-12-09 &middot; <span class="vencido">10 days overdue</span>' in _pedir(puerto)[2]


def test_sin_proyectos_legibles_la_configuracion_rota_no_lleva_barra(entorno, srv, puerto):
    import os
    from pathlib import Path
    Path(os.environ["RATIFACT_CONFIG"]).write_text("{roto", encoding="utf-8")
    estado, _, cuerpo = _pedir(puerto)
    assert estado == 200 and "<nav" not in cuerpo and "could not be read" in cuerpo
