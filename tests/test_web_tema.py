"""`ratifact web` theme: the palette is defined once per theme with the approved values, every text colour reads at
4.5:1 on every background it is used on, each colour has one single use, and sizes are relative and not too small."""
from __future__ import annotations

import re

import pytest

from ratifact.panel_estilos import ESTILO

CLARO = {"fondo": "#F6F0E4", "barra": "#E7E5E1", "tarjeta": "#FFFCF6", "letra": "#141210", "sec": "#4F4A44",
         "rojo": "#A8201A", "naranja": "#9A4300", "rosa": "#F8D9DA", "linea": "#CFC9BE"}
OSCURO = {"fondo": "#1A1714", "barra": "#26241F", "tarjeta": "#221F1B", "letra": "#F6F0E4", "sec": "#C9C2B6",
          "rojo": "#FF9088", "naranja": "#FFB066", "rosa": "#54292D", "linea": "#4A453D"}
# text colour -> backgrounds it is drawn on (letra: everywhere; sec: page, sidebar, cards; red: sidebar "not read",
# warnings and overdue on cards, totals; orange: the in-review total on its card)
USOS = {"letra": ("fondo", "barra", "tarjeta", "rosa"), "sec": ("fondo", "barra", "tarjeta"),
        "rojo": ("fondo", "barra", "tarjeta"), "naranja": ("fondo", "tarjeta")}
# variable -> exact selectors whose rules use it
USO_UNICO = {"rojo": {"nav.barra .noleido", ".noleido", "div.avisos h2", ".total.rojo strong", ".vencido"},
             "naranja": {".total.naranja strong"},
             "rosa": {"nav.barra a[aria-current]", ".periodos a[aria-current]"}}


def _variables(bloque: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z]+): (#[0-9A-Fa-f]{6})", bloque))


def _temas() -> tuple[dict, dict]:
    oscuro = re.search(r"@media \(prefers-color-scheme: dark\) \{(.*?)\n\}", ESTILO, re.S).group(1)
    return _variables(ESTILO.split("@media")[0]), _variables(oscuro)


def _luz(color: str) -> float:
    canales = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    claro, oscuro = sorted((_luz(a), _luz(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def test_colores_definidos_una_sola_vez_con_los_valores_aprobados():
    claro, oscuro = _temas()
    assert claro == CLARO and oscuro == OSCURO
    assert len(re.findall(r"#[0-9A-Fa-f]{3,8}\b", ESTILO)) == 18      # no other literal colour anywhere
    assert "prefers-color-scheme: dark" in ESTILO and "color-scheme: light dark" in ESTILO


@pytest.mark.parametrize("tema", ["claro", "oscuro"])
@pytest.mark.parametrize("texto", sorted(USOS))
def test_contraste_de_cada_color_de_letra_sobre_sus_fondos(tema, texto):
    paleta = _temas()[0 if tema == "claro" else 1]
    for fondo in USOS[texto]:
        assert contraste(paleta[texto], paleta[fondo]) >= 4.5, (tema, texto, fondo)


def test_todo_color_de_letra_usado_esta_en_la_tabla_de_contraste():
    usados = set(re.findall(r"(?<![-\w])color: var\(--([a-z]+)\)", ESTILO))
    assert usados == set(USOS)


def _reglas() -> list[tuple[str, str]]:
    return [(" ".join(sel.split()), cuerpo) for sel, cuerpo in re.findall(r"([^{}@]+)\{([^{}]*)\}", ESTILO)
            if not sel.strip().startswith(":root")]


@pytest.mark.parametrize("color", sorted(USO_UNICO))
def test_cada_color_tiene_un_solo_uso(color):
    selectores = {s.strip() for sel, cuerpo in _reglas() if f"var(--{color})" in cuerpo for s in sel.split(",")}
    assert selectores <= USO_UNICO[color] and selectores, selectores
    if color == "rosa":
        assert all("background" in c for s, c in _reglas() if "var(--rosa)" in c)


def test_letra_base_de_17_a_18_px_y_nada_menor_de_15_en_unidades_relativas():
    tamanos = re.findall(r"font-size: ([\d.]+)(\w+)", ESTILO)
    assert tamanos and all(u == "rem" for _, u in tamanos)
    assert min(float(v) for v, _ in tamanos) * 16 >= 15
    base = re.search(r"body \{[^}]*font-size: ([\d.]+)rem", ESTILO).group(1)
    assert 17 <= float(base) * 16 <= 18


def test_foco_visible_columna_unica_en_pantalla_angosta_y_sin_desplazamiento():
    assert "a:focus-visible" in ESTILO and "outline: 3px solid var(--letra)" in ESTILO
    angosto = ESTILO.split("@media (max-width: 899px)")[1]
    assert "grid-template-columns: minmax(0, 1fr)" in angosto and ".totales, .rejilla" in angosto
    assert "overflow-wrap: anywhere" in ESTILO.split("body {")[1].split("}")[0]
    assert "overflow-x" not in ESTILO and "width=device-width" not in ESTILO


def _regla(selector: str) -> str:
    return next(cuerpo for sel, cuerpo in _reglas() if sel == selector)


def test_el_numero_de_la_barra_queda_en_la_misma_fila_que_su_nombre():
    assert "display: flex" in _regla("nav.barra li") and "justify-content: space-between" in _regla("nav.barra li")
    assert "display: flex" not in _regla("nav.barra a") and "justify-content" not in _regla("nav.barra a")


def test_encabezados_ocultos_de_las_tarjetas_no_ocupan_ni_tapan_nada():
    assert "position: relative" in _regla(".tarjeta tr:first-child") and "overflow: hidden" in _regla(".tarjeta tr:first-child")
    th = _regla(".tarjeta th")
    assert "clip-path: inset(50%)" in th and "width: 1px" in th and "height: 1px" in th
    angosto = ESTILO.split("@media (max-width: 899px)")[1]
    assert "position: relative; height: 0" in angosto and "clip-path: inset(50%)" in angosto


def test_columnas_cortas_no_se_encogen_por_un_titulo_largo():
    assert "min-width: 10ch" in _regla("th, td") and "white-space: nowrap" in _regla("td.id, td.fecha")


def test_los_pares_de_colores_de_cada_regla_estan_en_la_tabla_de_contraste():
    """A rule that sets a text colour and a background, or a background alone (text then inherits --letra), must use
    a pair the contrast table covers, so adding a new combination without checking it fails here."""
    for sel, cuerpo in _reglas():
        fondo = re.search(r"background(?:-color)?: var\(--([a-z]+)\)", cuerpo)
        texto = re.search(r"(?<![-\w])color: var\(--([a-z]+)\)", cuerpo)
        if fondo:
            assert fondo.group(1) in USOS[texto.group(1) if texto else "letra"], (sel, cuerpo)
