"""Fixtures comunes: cada prueba corre contra una carpeta de proyectos temporal, con su propio projects.json,
log de telemetría y configuración de git aislada (no toca la configuración ni los proyectos reales)."""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_REPO))


@pytest.fixture(autouse=True)
def git_sin_mantenimiento(monkeypatch):
    """Ningún git lanzado durante la suite (por las pruebas o por el código de ratifact) corre mantenimiento ni gc
    automáticos: `git commit` lanza `git maintenance run --auto` desacoplado, que toma y suelta
    objects/maintenance.lock y hace inestable cualquier comparación del árbol de archivos (P-042). Va por variables
    de entorno (no por el gitconfig de `entorno`) para cubrir también las pruebas que no lo usan y no depender de
    GIT_CONFIG_GLOBAL. Pisa un GIT_CONFIG_COUNT previo del entorno del usuario; solo afecta a las pruebas."""
    for k, v in {"GIT_CONFIG_COUNT": "2",
                 "GIT_CONFIG_KEY_0": "maintenance.auto", "GIT_CONFIG_VALUE_0": "false",
                 "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0"}.items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Carpeta de proyectos vacía + variables de entorno que el servidor y git respetan."""
    base = tmp_path / "Projects"
    base.mkdir()
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("")
    variables = {
        "RATIFACT_CONFIG": str(tmp_path / "projects.json"),
        "RATIFACT_LOG": str(tmp_path / "logs" / "uso.jsonl"),
        "RATIFACT_BASE": str(base),
        "GIT_CONFIG_GLOBAL": str(gitconfig),     # sin firmas ni hooks del usuario
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "pruebas", "GIT_AUTHOR_EMAIL": "pruebas@local",
        "GIT_COMMITTER_NAME": "pruebas", "GIT_COMMITTER_EMAIL": "pruebas@local",
    }
    for vieja in ("MEMORIA_PROYECTOS_CONFIG", "MEMORIA_PROYECTOS_LOG", "MEMORIA_PROYECTOS_BASE"):
        monkeypatch.delenv(vieja, raising=False)
    for k, v in variables.items():
        monkeypatch.setenv(k, v)
    return {"base": base, "tmp": tmp_path, "env": variables}


# Módulos de ratifact en orden de dependencias. app va antes que las herramientas: al recargarlo se crea un `mcp`
# nuevo, y al recargar cada módulo de herramientas sus decoradores las registran en ese `mcp` (sin duplicados).
MODULOS_RATIFACT = [
    "ratifact.vocabulario", "ratifact.config", "ratifact.modelos", "ratifact.workers", "ratifact.delegacion", "ratifact.registros",
    "ratifact.catalogo", "ratifact.busqueda", "ratifact.listado", "ratifact.migracion_v2", "ratifact.esquema", "ratifact.plantillas",
    "ratifact.linea_base", "ratifact.rama_base", "ratifact.proyectos_aux", "ratifact.app",
    "ratifact.integraciones.base", "ratifact.integraciones.codegraph", "ratifact.integraciones.gentle_ai",
    "ratifact.integraciones.engram", "ratifact.integraciones.registro", "ratifact.integraciones",
    "ratifact.herramientas.contexto_documentos", "ratifact.herramientas.contexto_busqueda",
    "ratifact.herramientas.documentos_edicion", "ratifact.herramientas.decisiones",
    "ratifact.herramientas.objetivos",
    "ratifact.herramientas.pendientes_sesiones", "ratifact.estructura", "ratifact.herramientas.tareas_avisos",
    "ratifact.herramientas.tareas", "ratifact.herramientas.tareas_brief",
    "ratifact.herramientas.proyectos",
    "ratifact.herramientas", "ratifact.prompts",
]


_MODULOS_EXPUESTOS = (
    "ratifact.config", "ratifact.registros", "ratifact.esquema", "ratifact.plantillas", "ratifact.app",
    "ratifact.herramientas.contexto_documentos", "ratifact.herramientas.contexto_busqueda",
    "ratifact.herramientas.documentos_edicion", "ratifact.herramientas.decisiones",
    "ratifact.herramientas.objetivos", "ratifact.herramientas.pendientes_sesiones",
    "ratifact.herramientas.tareas", "ratifact.herramientas.tareas_brief",
    "ratifact.herramientas.proyectos", "ratifact.prompts",
)


def recargar_servidor():
    """Recarga cada módulo de ratifact (en orden de dependencias) para que lean las variables de entorno actuales
    (RATIFACT_CONFIG / _LOG / _BASE se leen al importar) y devuelve un espacio de nombres con las herramientas."""
    for nombre in MODULOS_RATIFACT:
        importlib.import_module(nombre)
    modulos = {nombre: importlib.reload(importlib.import_module(nombre)) for nombre in MODULOS_RATIFACT}
    espacio = {}
    for nombre in _MODULOS_EXPUESTOS:
        espacio.update({k: v for k, v in vars(modulos[nombre]).items() if not k.startswith("__")})
    espacio["mcp"] = modulos["ratifact.app"].mcp
    return SimpleNamespace(**espacio)


@pytest.fixture
def srv(entorno):
    """Módulo del servidor recargado para que lea la configuración del entorno de prueba."""
    return recargar_servidor()


def crear_repo(ruta: Path) -> Path:
    ruta.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(ruta)], check=True)
    (ruta / "docs").mkdir(exist_ok=True)
    (ruta / "docs" / "vision.md").write_text("# Visión\nUn lobo alfa lidera la manada.\n")
    subprocess.run(["git", "-C", str(ruta), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(ruta), "commit", "-q", "-m", "base"], check=True)
    return ruta


@pytest.fixture
def proyecto(srv, entorno):
    """Proyecto 'demo' registrado con registrar_proyecto (memoria en <base>/.ratifact/demo)."""
    repo = crear_repo(entorno["base"] / "demo" / "codigo")
    salida = srv.register_project(name="demo", path=str(repo))
    assert not salida.startswith("ERROR"), salida
    return {"nombre": "demo", "repo": repo, "mem": entorno["base"] / ".ratifact" / "demo"}


def log_git(repo: Path) -> list[str]:
    r = subprocess.run(["git", "-C", str(repo), "log", "--format=%s"], capture_output=True, text=True)
    return r.stdout.splitlines()


@pytest.fixture
def proyecto_v1(proyecto):
    """Igual que `proyecto`, pero su memoria es una memoria v1 (tests/memoria_v1.py) en un repo git limpio, todavía
    sin migrar: el primer acceso de cualquier herramienta la migra. `foto`: contenido antes de migrar."""
    import shutil
    from memoria_v1 import crear_memoria_v1
    shutil.rmtree(proyecto["mem"])
    return {**proyecto, "foto": crear_memoria_v1(proyecto["mem"])}


# ───────────────────────── hermeticidad: procesos vivos y espacio temporal de Claude Code (T-036) ─────────────────
# La suite no debe depender de lo que corra en la máquina (servidores `ratifact serve` vivos) ni de lo que haya en
# /tmp/claude-<uid>. Cada prueba arranca sin procesos vivos y con un espacio temporal vacío propio.
#
# Declarar el listado REAL de procesos: una prueba que de verdad quiere leerlos pide el fixture `procesos_reales` (en
# la firma: no añade líneas) o la marca `@pytest.mark.procesos_reales`. Sin declararlo, llegar al lector real
# (`procesos._correr_ps`, `procesos.procesos_vivos(PAQUETE)`, `instalacion.procesos_servidor()` o con Path("/proc"))
# falla con un mensaje que lo explica. Las llamadas simuladas (`correr=`, `proc=`, `vivos=`, `procesos=`) no se tocan.

MENSAJE_PROCESOS_REALES = (
    "Esta prueba llegó al listado REAL de procesos ({lector}) sin declararlo: la suite debe ser hermética. Simule el "
    "listado (correr=, proc=, vivos= o procesos=) o, si de verdad necesita leer los procesos de la máquina, declárelo "
    "pidiendo el fixture `procesos_reales` o con @pytest.mark.procesos_reales (ver tests/conftest.py)."
)


def pytest_configure(config):
    config.addinivalue_line("markers", "procesos_reales: la prueba declara que lee el listado real de procesos")


@pytest.fixture
def procesos_reales():
    """Declaración explícita: la prueba que lo pide (o lleva @pytest.mark.procesos_reales) lee procesos reales."""


class _SubprocessGuardado:
    """Proxy de `subprocess` para un módulo de ratifact: `run` de un listado `ps` falla; lo demás (git, etc.) pasa."""

    def __init__(self, real):
        self._real = real

    def run(self, args, *a, **k):
        if isinstance(args, (list, tuple)) and args and args[0] == "ps":
            pytest.fail(MENSAJE_PROCESOS_REALES.format(lector="`ps`"), pytrace=False)
        return self._real.run(args, *a, **k)

    def __getattr__(self, nombre):
        return getattr(self._real, nombre)


class _ProcesosSinVivos:
    """Proxy del módulo `procesos` dentro de doctor_vivos: ningún proceso vivo; el resto del módulo es el real."""

    def __init__(self, real):
        self._real = real

    def procesos_vivos(self, *a, **k):
        return []

    def __getattr__(self, nombre):
        return getattr(self._real, nombre)


@pytest.fixture(autouse=True)
def sin_procesos_reales(request, monkeypatch):
    """Sin declarar `procesos_reales`: doctor/upgrade/instalar y doctor_vivos ven cero procesos vivos, y cualquier
    lectura real directa (ps, /proc) falla con MENSAJE_PROCESOS_REALES. Todo se restaura con monkeypatch."""
    if "procesos_reales" in request.fixturenames or request.node.get_closest_marker("procesos_reales"):
        return
    from ratifact import doctor, doctor_vivos, instalacion, instalar, procesos, upgrade
    monkeypatch.setattr(procesos, "subprocess", _SubprocessGuardado(procesos.subprocess))
    monkeypatch.setattr(instalacion, "subprocess", _SubprocessGuardado(instalacion.subprocess))
    monkeypatch.setattr(doctor_vivos, "procesos", _ProcesosSinVivos(procesos))
    iterdir = Path.iterdir

    def iterdir_guardado(self, *a, **k):
        if str(self) == "/proc":
            pytest.fail(MENSAJE_PROCESOS_REALES.format(lector="/proc"), pytrace=False)
        return iterdir(self, *a, **k)

    monkeypatch.setattr(Path, "iterdir", iterdir_guardado)
    real = instalacion.procesos_servidor
    for modulo in (doctor, upgrade, instalar):               # defaults ligados al definir: se reasignan
        for fn in vars(modulo).values():
            if getattr(fn, "__module__", None) == modulo.__name__ and getattr(fn, "__defaults__", None):
                monkeypatch.setattr(fn, "__defaults__", tuple((lambda: []) if d is real else d for d in fn.__defaults__))


def aislar_espacio_temporal(monkeypatch, vacia):
    """RATIFACT_CLAUDE_CODE_TEMP apunta a `vacia`; CLAUDE_CODE_TMPDIR y TMPDIR del entorno de quien corre pytest se
    quitan para que, si una prueba borra la primera, la resolución no caiga en una carpeta real. TMPDIR solo se
    quita de os.environ del proceso de prueba (monkeypatch lo restaura); pytest ya fijó sus carpetas temporales."""
    monkeypatch.setenv("RATIFACT_CLAUDE_CODE_TEMP", str(vacia))
    monkeypatch.delenv("CLAUDE_CODE_TMPDIR", raising=False)
    monkeypatch.delenv("TMPDIR", raising=False)


@pytest.fixture(autouse=True)
def espacio_temporal_vacio(tmp_path_factory, monkeypatch):
    """El doctor no lee el espacio temporal real de Claude Code (/tmp/claude-<uid>): apunta a una carpeta vacía propia.
    Las pruebas que fijan RATIFACT_CLAUDE_CODE_TEMP o pasan su raíz lo siguen haciendo igual."""
    vacia = tmp_path_factory.mktemp("claude-temp-vacio")
    aislar_espacio_temporal(monkeypatch, vacia)
    return vacia
