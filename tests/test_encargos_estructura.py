"""Estructura de los encargos a trabajadores: intención primero, reglas de las decisiones, sin valores por defecto
añadidos, parar ante contradicciones. Skill (paso 2) y bloque Delegation (required y suggested)."""
import re
from pathlib import Path

import pytest

from test_delegacion import _en_curso, _settings  # noqa: F401

SKILL = Path(__file__).resolve().parent.parent / "ratifact" / "skills" / "run-task" / "SKILL.md"

FRASES = {
    "P1 intencion primero": ("starts with an intent block of 2 to 4 lines",
                             "paths, commands and prohibitions come after"),
    "P2 regla de cada decision": ("with its rule, never only its identifier",),
    "P3 contrastar con la spec": ("check it against the spec", "adds no hints, preferences or defaults",
                                  "as an open question for the worker to report"),
    "P4 parar y reportar": ("stop and report instead of following the letter",),
}
TODAS = [f for fs in FRASES.values() for f in fs]


def _ejecutar() -> str:
    t = SKILL.read_text(encoding="utf-8")
    return t[t.index("## 2. Execute"):t.index("## 3.")]


def _bloque(salida: str) -> str:
    return salida[salida.index("Delegation ("):]


@pytest.mark.parametrize("frase", TODAS)
def test_skill_paso_2_tiene_las_cuatro_reglas(frase):
    assert frase in _ejecutar()


@pytest.mark.parametrize("frase", TODAS)
def test_bloque_required_tiene_las_cuatro_reglas(srv, proyecto, frase):
    salida = _en_curso(srv)
    assert "Delegation (required" in salida
    assert frase in _bloque(salida)


@pytest.mark.parametrize("frase", TODAS)
def test_bloque_suggested_tiene_las_cuatro_reglas(srv, proyecto, frase):
    srv.update_project(name="demo", delegation="suggested")
    salida = _en_curso(srv)
    assert "Delegation (suggested" in salida
    assert frase in _bloque(salida)


def test_con_politica_off_el_bloque_no_agrega_nada(srv, proyecto):
    srv.update_project(name="demo", delegation="off")
    salida = _en_curso(srv)
    assert "Delegation" not in salida
    assert not any(f in salida for f in TODAS)


def test_la_spec_completa_sigue_en_el_bloque_required(srv, proyecto):
    assert "full task spec" in _bloque(_en_curso(srv))


def test_la_skill_conserva_autosuficiencia():
    t = _ejecutar()
    assert "self-sufficient" in t and "must not call ratifact tools" in t


def _ejemplo() -> str:
    m = re.search(r"```[^\n]*\n(.*?)```", _ejecutar(), re.S)
    assert m, "falta el ejemplo de encargo en un bloque de código"
    return m.group(1)


def test_ejemplo_de_encargo_bien_formado():
    lineas = [l for l in _ejemplo().splitlines() if l.strip()]
    assert len(lineas) <= 12
    assert lineas[0].lower().startswith("intent")
    texto = _ejemplo()
    assert re.search(r"(?im)^decisions?\b", texto) and "rule:" in texto.lower()
    assert re.search(r"(?im)^open question", texto)
    assert not re.search(r"\b(ADR|T|P)-?\d+\b", texto)
