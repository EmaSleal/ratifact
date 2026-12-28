"""`upgrade` y `doctor` con la configuración elegida por RATIFACT_CONFIG fuera de la ruta por defecto (ADR-080): al
día se deja como está; con claves en español o memorias en .memorias/ migra y avisa de quitar la variable; y la
sugerencia sin configuración por defecto distingue ambos casos. Todo en un HOME temporal."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import RAIZ_REPO, crear_repo, recargar_servidor
from memoria_v1 import crear_memoria_v1
from test_upgrade import arbol, hogar  # noqa: F401,F811  (fixtures)

NADA = "Nothing to do: everything is already upgraded."
ESPANOL = {"path": "ruta", "memory": "memoria", "writable": "escritura", "tests": "pruebas"}


def _en_espanol(datos: dict) -> dict:
    return {n: {ESPANOL.get(k, k): v for k, v in e.items()} for n, e in datos.items()}


def _escribir(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, indent=2) + "\n")


@pytest.fixture
def inst(hogar, entorno, tmp_path):  # noqa: F811
    """'uno' v2 con la memoria en <base>/.ratifact/uno y claves en inglés, en el archivo de RATIFACT_CONFIG."""
    base = entorno["base"]
    srv = recargar_servidor()
    salida = srv.register_project(name="uno", path=str(crear_repo(base / "uno" / "codigo")))
    assert not salida.startswith("ERROR"), salida
    config = Path(entorno["env"]["RATIFACT_CONFIG"])
    paquete = tmp_path / "site-packages" / "ratifact"       # instalación fija: doctor no pide nada sobre ella
    paquete.mkdir(parents=True)
    return {"base": base, "config": config, "datos": json.loads(config.read_text()), "home": hogar,
            "nueva": hogar / ".config" / "ratifact" / "projects.json", "paquete": paquete, "tmp": tmp_path}


def _upgrade(inst, capsys, aplicar=False) -> tuple[int, str]:
    from ratifact import upgrade
    codigo = upgrade.main(aplicar=aplicar, procesos=lambda: [], log_viejo=inst["tmp"] / "sin-log",
                          origen=inst["tmp"] / "sin-origen")
    return codigo, capsys.readouterr().out


def _acciones_config(inst) -> list[str]:
    """Las acciones de doctor sobre la configuración (las de clientes y enlaces no cuentan)."""
    from ratifact import doctor
    _, acciones = doctor.informe(lambda: [], inst["paquete"], inst["tmp"] / "sin-log")
    return [a for a in acciones if re.search(r"ratifact upgrade|RATIFACT_CONFIG|projects\.json|Configuration", a)]


def _preparar(caso: str, inst, monkeypatch) -> Path:
    """Deja la instalación del caso y devuelve el archivo de configuración en uso."""
    datos, config = inst["datos"], inst["config"]
    if caso in "cdh":
        datos = _en_espanol(datos)
    if caso == "e":
        vieja = inst["base"] / ".memorias" / "uno"
        vieja.parent.mkdir()
        os.rename(datos["uno"]["memory"], vieja)
        datos["uno"]["memory"] = str(vieja)
    if caso == "f":
        datos = {}
    if caso in "gh":
        config.unlink()
        monkeypatch.delenv("RATIFACT_CONFIG")
        config = inst["nueva"]
    _escribir(config, datos)
    if caso in "bd":
        _escribir(inst["nueva"], {"otro": {"path": "/x"}})
    return config


@pytest.mark.parametrize("caso", ["a", "b", "f", "g"])
def test_archivo_al_dia_no_se_toca(caso, inst, monkeypatch, capsys):
    config = _preparar(caso, inst, monkeypatch)
    antes = arbol(inst["tmp"])
    for aplicar in (False, True):
        assert _upgrade(inst, capsys, aplicar) == (0, f"Configuration: {config}\n{NADA}\n")
    assert arbol(inst["tmp"]) == antes                 # ni el archivo en uso ni el de por defecto; ninguno nuevo
    assert _acciones_config(inst) == []
    assert inst["nueva"].exists() == (caso in "bg")


def _quitar_variable(config: Path, cola: str) -> str:
    return (f"remove RATIFACT_CONFIG from every client and from your terminal (`unset RATIFACT_CONFIG`): it points at "
            f"{config}, which {cola}")


@pytest.mark.parametrize("caso", ["c", "e"])
def test_archivo_anterior_migra_y_avisa_de_quitar_la_variable(caso, inst, monkeypatch, capsys):
    config = _preparar(caso, inst, monkeypatch)
    original = config.read_bytes()
    srv = recargar_servidor()
    proyectos = srv.list_projects()
    aviso = _quitar_variable(config, "step 3 renames")
    codigo, salida = _upgrade(inst, capsys)
    assert codigo == 0 and f"  3. write {inst['nueva']} with English keys; rename {config} to " \
                           f"projects.json.bak-v1\n  3. {aviso}\n" in salida, salida
    assert f"run `RATIFACT_CONFIG={config} ratifact upgrade --apply`." in salida
    assert any(aviso in a for a in _acciones_config(inst))
    codigo, salida = _upgrade(inst, capsys, aplicar=True)
    assert codigo == 0, salida
    assert f"\n  {_quitar_variable(config, 'no longer exists')}\n" in salida.split("Done:")[1]
    assert not config.exists() and config.with_name("projects.json.bak-v1").read_bytes() == original
    if caso == "e":
        assert (inst["base"] / ".ratifact" / "uno").is_dir() and not (inst["base"] / ".memorias" / "uno").exists()
    monkeypatch.delenv("RATIFACT_CONFIG")                  # seguir el mensaje al pie de la letra
    srv = recargar_servidor()
    assert proyectos.startswith("- uno: ") and srv.list_projects() == proyectos
    assert _acciones_config(inst) == []


def test_al_dia_el_servidor_sigue_leyendo_el_archivo_de_la_variable(inst, monkeypatch, capsys):
    for caso, esperados in (("a", ["uno"]), ("f", [])):
        config = _preparar(caso, inst, monkeypatch)
        for aplicar in (None, True):
            if aplicar:
                assert _upgrade(inst, capsys, aplicar)[0] == 0
            recargar_servidor()
            from ratifact import config as cfg
            assert cfg.CONFIG == config and list(cfg._proyectos()) == esperados


def test_con_archivo_por_defecto_el_anterior_sigue_abortando(inst, monkeypatch, capsys):
    config = _preparar("d", inst, monkeypatch)
    antes = arbol(inst["tmp"])
    codigo, salida = _upgrade(inst, capsys, aplicar=True)
    assert codigo == 1 and "Aborted — nothing was changed:" in salida and arbol(inst["tmp"]) == antes
    assert (f"  - {inst['nueva']} already exists but the configuration in use is {config} (set by RATIFACT_CONFIG); "
            "merge them by hand.\n") in salida


def test_en_la_ruta_por_defecto_se_reescribe_sin_aviso(inst, monkeypatch, capsys):
    config = _preparar("h", inst, monkeypatch)
    codigo, salida = _upgrade(inst, capsys)
    assert codigo == 0 and f"3. rewrite {config} with English keys" in salida
    assert "RATIFACT_CONFIG" not in salida and "run `ratifact upgrade --apply`." in salida
    codigo, salida = _upgrade(inst, capsys, aplicar=True)
    assert codigo == 0 and "RATIFACT_CONFIG" not in salida
    assert json.loads(config.read_text()) == inst["datos"]


@pytest.mark.parametrize("datos_al_dia", [True, False])
def test_la_configuracion_anterior_a_1_1_sin_variable_migra(datos_al_dia, inst, monkeypatch, capsys):
    """El servidor ignora ~/.config/memoria-proyectos/projects.json: se copia aunque ya tenga claves en inglés, y no
    hay variable que quitar."""
    vieja = inst["home"] / ".config" / "memoria-proyectos" / "projects.json"
    _escribir(vieja, inst["datos"] if datos_al_dia else _en_espanol(inst["datos"]))
    inst["config"].unlink()
    monkeypatch.delenv("RATIFACT_CONFIG")
    codigo, salida = _upgrade(inst, capsys)
    assert codigo == 0 and f"3. write {inst['nueva']} with English keys; rename {vieja} to" in salida
    assert "RATIFACT_CONFIG" not in salida
    codigo, salida = _upgrade(inst, capsys, aplicar=True)
    assert codigo == 0 and "RATIFACT_CONFIG" not in salida
    assert json.loads(inst["nueva"].read_text()) == inst["datos"] and not vieja.exists()


def test_al_dia_con_memoria_v1_propia_y_vistas_viejas(inst, monkeypatch, capsys):
    """Los demás pasos siguen; la configuración queda intacta aunque exista también la de por defecto."""
    config = _preparar("b", inst, monkeypatch)
    propia = inst["base"] / "juego" / ".project"
    crear_memoria_v1(propia)
    datos = json.loads(config.read_text())
    datos["juego"] = {"path": str(crear_repo(inst["base"] / "juego" / "codigo")), "memory": str(propia)}
    _escribir(config, datos)
    uno = inst["base"] / ".ratifact" / "uno"
    (uno / "OPEN.md").write_text("vista vieja\n")
    subprocess.run(["git", "-C", str(uno), "commit", "-qam", "vista vieja"], check=True)
    antes = config.read_bytes(), inst["nueva"].read_bytes()
    codigo, salida = _upgrade(inst, capsys)
    assert codigo == 0 and "1. migrate juego" in salida and "regenerate DECISIONS.md/OPEN.md of uno" in salida
    assert "  2. " not in salida and "  3. " not in salida
    assert f"run `RATIFACT_CONFIG={config} ratifact upgrade --apply`." in salida
    codigo, salida = _upgrade(inst, capsys, aplicar=True)
    assert codigo == 0, salida
    assert "RATIFACT_CONFIG" not in salida
    assert json.loads((propia / "schema.json").read_text())["version"] == 2
    assert (uno / "OPEN.md").read_text() != "vista vieja\n"
    assert (config.read_bytes(), inst["nueva"].read_bytes()) == antes
    assert not list(inst["tmp"].rglob("*.bak-v1*"))


# ───────────────────────── sugerencia sin configuración por defecto ─────────────────────────

SHIM = """#!{python}
import sys
sys.path.insert(0, {raiz!r})
from ratifact import instalacion, rutas
instalacion.procesos_servidor = lambda *a, **k: []      # hermético: ni procesos, ni log ni origen reales
rutas.log_viejo = lambda *a, **k: None
rutas.origen = lambda *a, **k: None
from ratifact import cli
sys.exit(cli.main())
"""


def _shell(inst, comando: str) -> subprocess.CompletedProcess:
    """`comando` tal cual en un shell, con `ratifact` en el PATH y sin RATIFACT_CONFIG."""
    bin_ = inst["tmp"] / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "ratifact").write_text(SHIM.format(python=sys.executable, raiz=str(RAIZ_REPO)))
    (bin_ / "ratifact").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "RATIFACT_CONFIG"}
    env["PATH"] = f"{bin_}{os.pathsep}{env['PATH']}"
    return subprocess.run(["bash", "-c", comando], capture_output=True, text=True, env=env, cwd=inst["tmp"])


def _sugerencias(inst, monkeypatch, capsys, candidata: Path) -> dict[str, str]:
    """El mensaje que dan upgrade, doctor e install con `candidata` en uso por un servidor y sin config por defecto."""
    from ratifact import doctor, instalar, rutas, upgrade
    from ratifact.instalacion import Proceso
    monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
    monkeypatch.setattr(rutas, "origen", lambda *a, **k: None)
    procesos = lambda: [Proceso(5, "ratifact serve", candidata, por_variable=True)]
    assert upgrade.main(procesos=procesos, origen=inst["tmp"] / "sin-origen") == 1
    hint = capsys.readouterr().out.split("Hint: ")[1].strip()
    _, acciones = doctor.informe(procesos, inst["paquete"], inst["tmp"] / "sin-log")
    plan = instalar.planificar("/bin/ratifact", inst["paquete"], claude=None, procesos=procesos)
    assert plan.config is None
    mensaje = hint.removesuffix(".")
    assert [a for a in acciones if a.endswith(f"Hint: {mensaje}.")] and plan.avisos == [mensaje]
    return mensaje


def _candidata(inst, datos) -> Path:
    ruta = inst["tmp"] / "otra carpeta" / "projects.json"       # con espacio: el comando se ejecuta tal cual
    _escribir(ruta, datos)
    inst["config"].unlink()
    return ruta


def _cabecera(inst) -> str:
    return (f"the default configuration {inst['nueva']} does not exist, but a projects.json is in use (running "
            "servers or next to the source install): ")


def test_sugerencia_de_un_archivo_al_dia_permite_usarlo(inst, monkeypatch, capsys):
    ruta = _candidata(inst, inst["datos"])
    mensaje = _sugerencias(inst, monkeypatch, capsys, ruta)
    assert mensaje == (f"{_cabecera(inst)}{ruta} is up to date: use it with `export RATIFACT_CONFIG='{ruta}'` in your "
                       f"terminal, and set RATIFACT_CONFIG={ruta} in the environment of every client")
    comando = re.findall("`([^`]+)`", mensaje)[0]
    antes = ruta.read_bytes()
    r = _shell(inst, f"{comando} && ratifact upgrade && ratifact upgrade --apply && {sys.executable} -c "
                     f"'import sys; sys.path.insert(0, \"{RAIZ_REPO}\"); from ratifact import config; "
                     "print(sorted(config._proyectos()))'")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count(NADA) == 2 and r.stdout.endswith("['uno']\n") and ruta.read_bytes() == antes


def test_sugerencia_de_un_archivo_anterior_lo_migra(inst, monkeypatch, capsys):
    ruta = _candidata(inst, _en_espanol(inst["datos"]))
    mensaje = _sugerencias(inst, monkeypatch, capsys, ruta)
    assert mensaje == (f"{_cabecera(inst)}{ruta} is from an older version: review the plan with "
                       f"`RATIFACT_CONFIG='{ruta}' ratifact upgrade`")
    plan = _shell(inst, re.findall("`([^`]+)`", mensaje)[0])
    assert plan.returncode == 0, plan.stdout + plan.stderr
    aplicar = re.search(r"run `([^`]+ --apply)`", plan.stdout).group(1)     # el plan dice cómo aplicarlo
    r = _shell(inst, aplicar)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(inst["nueva"].read_text()) == inst["datos"] and not ruta.exists()


@pytest.mark.parametrize("contenido,motivo", [("{roto", "is not valid JSON"), ("[1]", "is not a JSON object"),
                                              (b"\xff\xfe", "is not valid JSON"), (None, "could not be read")])
def test_sugerencia_de_un_archivo_ilegible_lo_dice(contenido, motivo, inst, monkeypatch, capsys):
    ruta = _candidata(inst, {})
    if contenido is None:
        ruta.chmod(0)
        if os.access(ruta, os.R_OK):
            pytest.skip("los permisos no impiden leer (root)")
    else:
        ruta.write_bytes(contenido if isinstance(contenido, bytes) else contenido.encode())
    mensaje = _sugerencias(inst, monkeypatch, capsys, ruta)
    assert mensaje.startswith(f"{_cabecera(inst)}{ruta} {motivo}"), mensaje
    assert "up to date" not in mensaje and "`" not in mensaje


def test_sugerencia_con_varias_candidatas_de_estado_distinto(inst):
    from ratifact.upgrade import mensaje_sugerencia
    al_dia, anterior = inst["tmp"] / "a.json", inst["tmp"] / "b.json"
    _escribir(al_dia, inst["datos"])
    _escribir(anterior, _en_espanol(inst["datos"]))
    mensaje = mensaje_sugerencia([al_dia, anterior])
    assert f"(choose one): {al_dia} is up to date: " in mensaje
    assert f"; {anterior} is from an older version: " in mensaje
