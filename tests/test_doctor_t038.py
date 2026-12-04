"""Doctor: temporary-folder resolution order and main_branch / size_baseline lines."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ratifact import doctor, doctor_espacio_temporal as temp_doctor
from ratifact.instalacion import Instalacion, Proyecto
from test_upgrade import hogar, vieja  # noqa: F401  (fixtures)

UID = os.getuid()
ENTRADA_PROD = {"main_branch": "prod", "size_baseline": "docs/tamano.md"}
ENV = "RATIFACT_CLAUDE_CODE_TEMP"


def _entorno(monkeypatch, plataforma="linux", **variables):
    for nombre in (ENV, "CLAUDE_CODE_TMPDIR", "TMPDIR"):
        monkeypatch.delenv(nombre, raising=False)
    for nombre, valor in variables.items():
        monkeypatch.setenv(nombre, valor)
    monkeypatch.setattr(temp_doctor.sys, "platform", plataforma)


def test_gana_la_variable_propia(monkeypatch):
    _entorno(monkeypatch, RATIFACT_CLAUDE_CODE_TEMP="/own", CLAUDE_CODE_TMPDIR="/x")
    assert temp_doctor.resolver_base() == (Path("/own"), "RATIFACT_CLAUDE_CODE_TEMP")


def test_claude_code_tmpdir(monkeypatch):
    _entorno(monkeypatch, CLAUDE_CODE_TMPDIR="/x")
    assert temp_doctor.resolver_base() == (Path(f"/x/claude-{UID}"), "CLAUDE_CODE_TMPDIR")


def test_claude_code_tmpdir_gana_a_tmpdir_en_linux(monkeypatch):
    _entorno(monkeypatch, CLAUDE_CODE_TMPDIR="/x", TMPDIR="/y")
    assert temp_doctor.resolver_base() == (Path(f"/x/claude-{UID}"), "CLAUDE_CODE_TMPDIR")


def test_tmpdir_en_linux(monkeypatch):
    _entorno(monkeypatch, TMPDIR="/y")
    assert temp_doctor.resolver_base() == (Path(f"/y/claude-{UID}"), "TMPDIR")


def test_tmpdir_en_macos_no_cuenta(monkeypatch):
    _entorno(monkeypatch, plataforma="darwin", TMPDIR="/y")
    assert temp_doctor.resolver_base() == (Path(f"/tmp/claude-{UID}"), "default")


def test_claude_code_tmpdir_vacio_no_cuenta(monkeypatch):
    _entorno(monkeypatch, CLAUDE_CODE_TMPDIR="")
    assert temp_doctor.resolver_base() == (Path(f"/tmp/claude-{UID}"), "default")


def test_claude_code_tmpdir_vacio_cae_a_tmpdir_en_linux(monkeypatch):
    _entorno(monkeypatch, CLAUDE_CODE_TMPDIR="", TMPDIR="/y")
    assert temp_doctor.resolver_base() == (Path(f"/y/claude-{UID}"), "TMPDIR")


def test_sin_nada_es_el_valor_por_defecto(monkeypatch):
    _entorno(monkeypatch)
    assert temp_doctor.resolver_base() == (Path(f"/tmp/claude-{UID}"), "default")


def test_carpeta_inexistente_repite_la_regla(tmp_path, monkeypatch):
    _entorno(monkeypatch, CLAUDE_CODE_TMPDIR=str(tmp_path / "nada"))
    lineas = temp_doctor.seccion()
    base = tmp_path / "nada" / f"claude-{UID}"
    assert lineas[1] == f"  Folder: {base} (rule: CLAUDE_CODE_TMPDIR)"
    assert lineas[2] == ("  Not found (rule: CLAUDE_CODE_TMPDIR); this is not an error. The location follows the "
                         "Claude Code documentation for macOS and Linux (Windows is not covered); set "
                         "RATIFACT_CLAUDE_CODE_TEMP to point to another folder.")
    assert len(lineas) == 3


PROBE = "tests/test_doctor_t038.py::test_sonda_de_aislamiento"


def test_sonda_de_aislamiento(monkeypatch):
    """Probe run by the test below inside a nested pytest; on its own it checks what the fixture leaves in place."""
    acciones: list[str] = []
    lineas = temp_doctor.seccion(acciones)
    assert "(rule: RATIFACT_CLAUDE_CODE_TEMP)" in lineas[1]
    assert not any("dump.sql" in l for l in lineas) and acciones == []
    assert "CLAUDE_CODE_TMPDIR" not in os.environ and "TMPDIR" not in os.environ
    monkeypatch.delenv(ENV)                       # a test that drops the variable must not land on a polluted folder
    assert temp_doctor.resolver_base() == (Path(f"/tmp/claude-{UID}"), "default")     # pure computation, reads nothing


def test_el_fixture_aisla_con_las_variables_del_corredor(tmp_path):
    """Literal proof: a nested pytest starts with CLAUDE_CODE_TMPDIR and TMPDIR pointing at a folder with a dump and
    without RATIFACT_CLAUDE_CODE_TEMP, so the repository's own autouse fixture is what isolates the probe."""
    sucia = tmp_path / "sucia"
    (sucia / f"claude-{UID}").mkdir(parents=True)
    (sucia / f"claude-{UID}" / "dump.sql").write_text("")
    entorno = {k: v for k, v in os.environ.items() if k != ENV}
    entorno.update(CLAUDE_CODE_TMPDIR=str(sucia), TMPDIR=str(sucia), PYTHONDONTWRITEBYTECODE="1")
    raiz = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 'bt'}",
                        PROBE], cwd=raiz, env=entorno, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "1 passed" in r.stdout, r.stdout + r.stderr
    assert sorted(p.name for p in sucia.rglob("*")) == [f"claude-{UID}", "dump.sql"]


# ───────────────────────── B: main_branch / size_baseline ─────────────────────────

def _git(raiz, *args):
    subprocess.run(["git", "-C", str(raiz), *args], check=True, capture_output=True)


def _repo(raiz, rama="prod", archivo="docs/tamano.md"):
    raiz.mkdir(parents=True)
    _git(raiz, "init", "-q", "-b", rama)
    (raiz / "docs").mkdir()
    (raiz / archivo).write_text("x\n")
    _git(raiz, "add", ".")
    _git(raiz, "commit", "-q", "-m", "init")
    return raiz


def _informe(tmp_path, codigo, entrada):
    inst = Instalacion(config=tmp_path / "cfg", datos={}, base=tmp_path,
                       proyectos=[Proyecto("demo", entrada, codigo, tmp_path / "mem", "outside")])
    acciones: list[str] = []
    return doctor._proyectos(SimpleNamespace(inst=inst), acciones), acciones


def _sin_campos(tmp_path, codigo, entrada):
    """Actions for the same project with the two fields removed."""
    limpia = {k: v for k, v in entrada.items() if k not in ("main_branch", "size_baseline")}
    return _informe(tmp_path, codigo, limpia)[1]


def _nuevas(lineas):
    return [l for l in lineas if "main_branch" in l or "size_baseline" in l]


def test_ambos_campos_con_baseline_presente(tmp_path, entorno):
    repo = _repo(tmp_path / "code")
    lineas, acciones = _informe(tmp_path, repo, ENTRADA_PROD)
    assert _nuevas(lineas) == ["    main_branch: prod", "    size_baseline: docs/tamano.md (found in prod)"]
    assert acciones == _sin_campos(tmp_path, repo, ENTRADA_PROD)


def test_baseline_ausente_en_la_rama_avisa(tmp_path, entorno):
    repo = _repo(tmp_path / "code")
    entrada = {"main_branch": "prod", "size_baseline": "docs/otro.md"}
    lineas, acciones = _informe(tmp_path, repo, entrada)
    assert _nuevas(lineas)[1] == "    size_baseline: docs/otro.md (NOT FOUND in prod)"
    assert acciones == _sin_campos(tmp_path, repo, entrada)


def test_rama_principal_inexistente(tmp_path, entorno):
    repo = _repo(tmp_path / "code", rama="dev")
    lineas, acciones = _informe(tmp_path, repo, ENTRADA_PROD)
    assert _nuevas(lineas)[1] == "    size_baseline: docs/tamano.md (main branch not found)"
    assert acciones == _sin_campos(tmp_path, repo, ENTRADA_PROD)


def test_sin_campos_no_hay_lineas_nuevas(tmp_path, entorno):
    repo = _repo(tmp_path / "code")
    lineas, _ = _informe(tmp_path, repo, {})
    assert _nuevas(lineas) == []
    con_campos, _ = _informe(tmp_path, repo, ENTRADA_PROD)          # contrast: the same project with the fields
    assert len(_nuevas(con_campos)) == 2 and len(con_campos) == len(lineas) + 2


def test_varios_repositorios_por_repo(tmp_path, entorno):
    raiz = tmp_path / "multi"
    _repo(raiz / "api")
    _repo(raiz / "web", rama="main")
    entrada = {"main_branch": {"api": "prod"},
               "size_baseline": {"api": "docs/tamano.md", "web": "docs/tamano.md", "gone": "docs/tamano.md"}}
    lineas, acciones = _informe(tmp_path, raiz, entrada)
    assert _nuevas(lineas) == [
        "    repo api: main_branch: prod",
        "    repo api: size_baseline: docs/tamano.md (found in prod)",
        "    repo gone: size_baseline: docs/tamano.md (code folder not found)",
        "    repo web: size_baseline: docs/tamano.md (found in main)",
    ]
    assert acciones == _sin_campos(tmp_path, raiz, entrada)


def test_carpeta_que_no_es_git_no_falla(tmp_path):
    (tmp_path / "plano").mkdir()
    lineas, _ = _informe(tmp_path, tmp_path / "plano", {"size_baseline": "a.md"})
    assert _nuevas(lineas) == ["    size_baseline: a.md (not a git repository)"]


def test_la_comprobacion_no_toca_arbol_ni_indice(tmp_path, entorno):
    repo = _repo(tmp_path / "code")
    (repo / "suelto.txt").write_text("y")
    (repo / "docs" / "tamano.md").write_text("cambiado\n")
    _git(repo, "add", "suelto.txt")
    estado = lambda: subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True,
                                    text=True, check=True).stdout
    antes = estado()
    indice = (repo / ".git" / "index").read_bytes()
    lineas, _ = _informe(tmp_path, repo, {"main_branch": "prod", "size_baseline": "docs/tamano.md"})
    assert "(found in prod)" in "\n".join(lineas)
    assert estado() == antes and (repo / ".git" / "index").read_bytes() == indice



def test_el_codigo_de_salida_no_cambia_con_los_campos(tmp_path, vieja, entorno, capsys):
    paquete = tmp_path / "site-packages" / "ratifact"
    paquete.mkdir(parents=True)
    config = Path(entorno["env"]["MEMORIA_PROYECTOS_CONFIG"])

    def correr():
        codigo = doctor.main(procesos=lambda: [], paquete=paquete, vivos=lambda: [])
        salida = capsys.readouterr().out
        return codigo, salida, salida.split("Pending actions:")[1]

    sin = correr()
    datos = json.loads(config.read_text())
    datos["dos"].update(main_branch="prod", size_baseline="docs/tamano.md")
    config.write_text(json.dumps(datos))
    con = correr()
    assert "    main_branch: prod" in con[1] and "main_branch" not in sin[1]
    assert con[0] == sin[0] and con[2] == sin[2]
