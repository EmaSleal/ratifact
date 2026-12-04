"""Hermeticidad de la suite (T-036): sin procesos vivos de la máquina ni lectura del espacio temporal real de Claude
Code. La protección y su declaración (`procesos_reales`) viven en tests/conftest.py."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import MENSAJE_PROCESOS_REALES, RAIZ_REPO
from ratifact import doctor, doctor_espacio_temporal, doctor_vivos, instalacion, instalar, procesos, upgrade

pytest_plugins = ["pytester"]
PAQUETE = RAIZ_REPO / "ratifact"
DIR_TESTS = Path(__file__).resolve().parent

CONFTEST = f"""
import importlib.util
spec = importlib.util.spec_from_file_location("conftest_suite", {str(DIR_TESTS / "conftest.py")!r})
suite = importlib.util.module_from_spec(spec)
spec.loader.exec_module(suite)          # las fixtures y pytest_configure reales de la suite
globals().update({{k: v for k, v in vars(suite).items() if not k.startswith("__")}})
"""
CABECERA = f"""
import subprocess
from pathlib import Path
from ratifact import doctor_vivos, instalacion, procesos
PAQUETE = Path({str(PAQUETE)!r})
"""


@pytest.fixture
def pytester_suite(pytester, monkeypatch):
    monkeypatch.setenv("COLUMNS", "40")        # terminal estrecha: el mensaje debe salir entero, en una sola línea
    pytester.makeconftest(CONFTEST)
    return pytester


def _correr(pytester, cuerpo):
    pytester.makepyfile(test_interno=CABECERA + cuerpo)
    return pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")


def _mensaje(lector):
    return ("Esta prueba llegó al listado REAL de procesos (" + lector + ") sin declararlo: la suite debe ser "
            "hermética. Simule el listado (correr=, proc=, vivos= o procesos=) o, si de verdad necesita leer los "
            "procesos de la máquina, declárelo pidiendo el fixture `procesos_reales` o con "
            "@pytest.mark.procesos_reales (ver tests/conftest.py).")


LECTOR_SERVIDOR = "/proc" if Path("/proc").is_dir() else "`ps`"
LECTURAS = {
    "ps_directo": ("procesos._correr_ps()", "`ps`"),
    "listado_con_defaults": ("procesos.procesos_vivos(PAQUETE)", "`ps`"),
    "servidor_por_defecto": ("instalacion.procesos_servidor()", LECTOR_SERVIDOR),
    "servidor_con_proc_real": ("instalacion.procesos_servidor(Path('/proc'))", LECTOR_SERVIDOR),
}


def test_el_texto_literal_coincide_con_el_de_conftest():
    assert MENSAJE_PROCESOS_REALES.format(lector="`ps`") == _mensaje("`ps`")


@pytest.mark.parametrize("nombre", LECTURAS)
def test_leer_procesos_reales_sin_declarar_falla_con_el_mensaje(pytester_suite, nombre):
    llamada, lector = LECTURAS[nombre]
    r = _correr(pytester_suite, f"def test_x():\n    {llamada}\n")
    r.assert_outcomes(failed=1)
    assert _mensaje(lector) in r.stdout.str().splitlines()      # entero y en una línea, con terminal de 40 columnas


def test_el_fallo_de_la_proteccion_no_lo_absorbe_el_except_de_doctor_vivos(pytester_suite):
    r = _correr(pytester_suite, """
def test_x():
    try:
        procesos.procesos_vivos(PAQUETE)
    except (OSError, subprocess.SubprocessError):
        pass
""")
    r.assert_outcomes(failed=1)
    assert _mensaje("`ps`") in r.stdout.str().splitlines()


@pytest.mark.parametrize("declaracion", [["def test_x(procesos_reales):"], ["@pytest.mark.procesos_reales", "def test_x():"]])
def test_declarado_llega_al_lector_real(pytester_suite, declaracion):
    r = _correr(pytester_suite, f"""
import pytest
{chr(10).join(declaracion)}
    assert isinstance(procesos._correr_ps(), str)
    assert isinstance(instalacion.procesos_servidor(), list)
    assert isinstance(instalacion.procesos_servidor(Path('/proc')), list)
""")
    r.assert_outcomes(passed=1)


def test_la_declaracion_no_deja_marca_desconocida(pytester_suite):
    r = _correr(pytester_suite, "import pytest\n" + "\n".join(["@pytest.mark.procesos_reales", "def test_x():", "    pass"]))
    r.assert_outcomes(passed=1)
    assert "PytestUnknownMarkWarning" not in r.stdout.str()


def test_doctor_vivos_ve_cero_procesos_sin_declarar():
    assert doctor_vivos._listar(PAQUETE, None) == ([], "")


def test_los_defaults_de_doctor_upgrade_e_instalar_no_leen_procesos_reales():
    for fn in (doctor.informe, doctor.main, upgrade.planificar, upgrade.main, instalar.planificar, instalar.main):
        assert instalacion.procesos_servidor not in fn.__defaults__, fn.__qualname__
        assert [d for d in fn.__defaults__ if callable(d) and d.__name__ == "<lambda>"][0]() == []


def test_lo_simulado_no_se_toca(tmp_path):
    ps = "  10 1 Mon Jan  1 00:00:00 2026 ratifact serve\n"
    assert procesos.procesos_vivos(tmp_path, correr=lambda: ps, registros=tmp_path)[0].registrado is False
    (tmp_path / "proc").mkdir()
    assert instalacion.procesos_servidor(proc=tmp_path / "proc") == []


def test_espacio_temporal_propio_y_vacio(espacio_temporal_vacio):
    assert os.environ["RATIFACT_CLAUDE_CODE_TEMP"] == str(espacio_temporal_vacio)
    assert espacio_temporal_vacio.is_dir() and not list(espacio_temporal_vacio.iterdir())


def test_doctor_no_anade_la_accion_del_espacio_temporal_aunque_el_real_tenga_sensibles(tmp_path, monkeypatch):
    falso = tmp_path / "claude-falso"
    falso.mkdir()
    (falso / "dump.sql").write_text("")
    monkeypatch.setattr(doctor_espacio_temporal, "DEFAULT_ROOT", falso)
    acciones: list[str] = []
    texto = "\n".join(doctor_espacio_temporal.seccion(acciones))
    assert acciones == [] and "dump.sql" not in texto
    _, acciones = doctor.informe(procesos=lambda: [], vivos=lambda: [])
    assert not any("dump.sql" in a or "temporary" in a.lower() for a in acciones)
