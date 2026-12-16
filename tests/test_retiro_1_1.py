"""Pruebas de T-042 (retiro 1.1 parte A): alias de rutas v1, variables MEMORIA_PROYECTOS_*,
detección de copia de trabajo sin servidor.py, retiro del respaldo de projects.json y centinela esquema.json."""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from conftest import crear_repo, recargar_servidor
from memoria_v1 import crear_memoria_v1
from ratifact import app, config, doctor, esquema, informe, rutas, upgrade


# ───────────────────────── criterio 1 y 2: sin alias de rutas v1 ─────────────────────────

def test_criterio_1_rutas_v1_no_se_traducen_ni_graban_alias_ruta(srv, proyecto):
    srv.create_task(project="demo", title="Primera", goal="g", acceptance_criteria="c")
    ok = srv.read_document(project="demo", path=".project/DECISIONS.md")
    assert ok.startswith("# Decisions") and "(→ " not in ok

    salida_vista = srv.read_document(project="demo", path=".project/acuerdos.md")
    assert salida_vista == "ERROR: .project/acuerdos.md does not exist.", salida_vista
    assert "(→ " not in salida_vista

    filas = [json.loads(l) for l in app.LOG_USO.read_text(encoding="utf-8").splitlines()]
    lecturas = [f for f in filas if f["herramienta"] == "read_document"]
    assert len(lecturas) == 2
    assert all("alias_ruta" not in f for f in lecturas), lecturas


def test_criterio_1_y_resolucion_3_carpeta_v1_con_id_no_resuelve(srv, proyecto):
    srv.create_task(project="demo", title="Primera", goal="g", acceptance_criteria="c")
    salida = srv.read_document(project="demo", path=".project/tareas/T-001.md")
    assert salida == "ERROR: .project/tareas/T-001.md does not exist.", salida
    assert "(→ " not in salida
    filas = [json.loads(l) for l in app.LOG_USO.read_text(encoding="utf-8").splitlines()]
    assert "alias_ruta" not in [f for f in filas if f["herramienta"] == "read_document"][-1]


def test_criterio_2_report_sin_linea_de_alias_y_acepta_log_antiguo(tmp_path, capsys):
    log = tmp_path / "uso.jsonl"
    import datetime as dt
    ts = dt.datetime.now().isoformat(timespec="seconds")
    filas = [
        {"ts": ts, "herramienta": "read_document", "proyecto": "demo", "ms": 1.0,
         "resp_chars": 40, "error": False, "ruta": ".project/acuerdos.md",
         "alias_ruta": ".project/DECISIONS.md"},
        {"ts": ts, "herramienta": "list_documents", "proyecto": "demo", "ms": 1.0,
         "resp_chars": 40, "error": False, "carpeta": ".project"},
    ]
    log.write_text("\n".join(json.dumps(f) for f in filas) + "\n", encoding="utf-8")
    informe.main(["--log", str(log)])
    salida = capsys.readouterr().out
    assert "v1 paths translated" not in salida
    assert "read_document" in salida


# ───────────────────────── criterio 3: MEMORIA_PROYECTOS_* ignoradas con aviso ─────────────────────────

@pytest.mark.parametrize("sufijo", ["CONFIG", "LOG", "BASE"])
def test_criterio_3_variables_viejas_se_ignoran_con_aviso_unico(tmp_path, monkeypatch, capsys, sufijo):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    for s in ("CONFIG", "LOG", "BASE"):
        monkeypatch.delenv(f"RATIFACT_{s}", raising=False)
        monkeypatch.delenv(f"MEMORIA_PROYECTOS_{s}", raising=False)

    vieja = tmp_path / f"vieja_{sufijo.lower()}"
    if sufijo == "CONFIG":
        vieja.write_text("{}", encoding="utf-8")
    elif sufijo == "BASE":
        vieja.mkdir()
    monkeypatch.setenv(f"MEMORIA_PROYECTOS_{sufijo}", str(vieja))

    importlib.reload(config)
    importlib.reload(app)
    err = capsys.readouterr().err

    if sufijo == "CONFIG":
        assert config.CONFIG == home / ".config" / "ratifact" / "projects.json"
        assert config.CONFIG != vieja
    elif sufijo == "LOG":
        assert app.LOG_USO == home / ".local" / "state" / "ratifact" / "uso.jsonl"
        assert app.LOG_USO != vieja
    else:
        assert config.BASE_PROYECTOS == (home / "Projects").resolve()
        assert config.BASE_PROYECTOS != vieja.resolve()

    esperado = f"ratifact: MEMORIA_PROYECTOS_{sufijo} is ignored since 1.1; rename it to RATIFACT_{sufijo}."
    assert err.splitlines().count(esperado) == 1, err
    # Segunda consulta en el mismo proceso: no repite el aviso
    assert config._entorno(sufijo) is None
    assert capsys.readouterr().err == ""

    # Con ambas definidas: gana RATIFACT_* y no emite aviso en stderr
    nueva = tmp_path / f"nueva_{sufijo.lower()}"
    if sufijo == "BASE":
        nueva.mkdir()
    monkeypatch.setenv(f"RATIFACT_{sufijo}", str(nueva))
    importlib.reload(config)
    importlib.reload(app)
    err_ambas = capsys.readouterr().err
    assert f"MEMORIA_PROYECTOS_{sufijo}" not in err_ambas
    if sufijo == "CONFIG":
        assert config.CONFIG == nueva
    elif sufijo == "LOG":
        assert app.LOG_USO == nueva
    else:
        assert config.BASE_PROYECTOS == nueva.resolve()


# ───────────────────────── criterio 4: doctor reporta variables ignoradas desde 1.1 ─────────────────────────

def test_criterio_4_doctor_reporta_variables_ignoradas_desde_1_1(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    cfg = home / ".config" / "ratifact" / "projects.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    for s in ("CONFIG", "LOG", "BASE"):
        monkeypatch.delenv(f"RATIFACT_{s}", raising=False)
        monkeypatch.delenv(f"MEMORIA_PROYECTOS_{s}", raising=False)
    monkeypatch.setenv("MEMORIA_PROYECTOS_CONFIG", str(tmp_path / "otro.json"))
    monkeypatch.setattr("shutil.which", lambda *_a, **_k: None)
    instalado = tmp_path / "site-packages" / "ratifact"
    instalado.mkdir(parents=True)

    sin_log_viejo = tmp_path / "sin-log.jsonl"
    codigo = doctor.main(procesos=lambda: [], paquete=instalado, log_viejo=sin_log_viejo)
    salida = capsys.readouterr().out
    assert codigo == 1
    assert "is deprecated (removed in 1.1)" not in salida
    assert "Ignored variables: MEMORIA_PROYECTOS_CONFIG" in salida
    assert "  - MEMORIA_PROYECTOS_CONFIG is ignored since 1.1: rename it to RATIFACT_CONFIG" in salida

    monkeypatch.delenv("MEMORIA_PROYECTOS_CONFIG")
    codigo2 = doctor.main(procesos=lambda: [], paquete=instalado, log_viejo=sin_log_viejo)
    salida2 = capsys.readouterr().out
    assert "Ignored variables: none" in salida2
    assert "Pending actions: none" in salida2
    assert codigo2 == 0, salida2


# ───────────────────────── criterio 6: sin respaldo de projects.json ni redirección .bak-v1 ─────────────────────────

def test_criterio_6_sin_respaldo_memoria_proyectos(tmp_path, monkeypatch):
    home = tmp_path / "home"
    vieja = home / ".config" / "memoria-proyectos" / "projects.json"
    vieja.parent.mkdir(parents=True)
    vieja.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    for s in ("CONFIG", "LOG", "BASE"):
        monkeypatch.delenv(f"RATIFACT_{s}", raising=False)
        monkeypatch.delenv(f"MEMORIA_PROYECTOS_{s}", raising=False)

    assert config._ruta_config() == home / ".config" / "ratifact" / "projects.json"


def test_criterio_6_sin_redireccion_bak_v1(tmp_path, monkeypatch):
    home = tmp_path / "home"
    nueva = home / ".config" / "ratifact" / "projects.json"
    nueva.parent.mkdir(parents=True)
    nueva.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    for s in ("CONFIG", "LOG", "BASE"):
        monkeypatch.delenv(f"RATIFACT_{s}", raising=False)
        monkeypatch.delenv(f"MEMORIA_PROYECTOS_{s}", raising=False)

    apuntada = tmp_path / "renombrado" / "projects.json"
    apuntada.parent.mkdir(parents=True)
    rutas.respaldo(apuntada).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("RATIFACT_CONFIG", str(apuntada))
    assert config._ruta_config() == apuntada

    importlib.reload(config)
    with pytest.raises(config.ErrorMemoria, match=f"Configuration file {apuntada} does not exist."):
        config._proyectos()


# ───────────────────────── criterio 7: sin centinela esquema.json en memorias nuevas/actualizadas ─────────────────────────

def test_criterio_7_no_escribe_centinela_y_no_borra_en_v2_existente(srv, proyecto, monkeypatch):
    mem = proyecto["mem"]
    assert (mem / "schema.json").is_file()
    assert not (mem / "esquema.json").exists()

    # Cambio de versión en memoria nueva: escribe schema.json y NO escribe esquema.json
    monkeypatch.setattr(esquema, "VERSION_ESQUEMA", 3)
    monkeypatch.setattr(esquema, "MIGRACIONES", {**esquema.MIGRACIONES, 3: lambda _m: []})
    srv.list_documents(project="demo", folder=".project/tasks")
    assert json.loads((mem / "schema.json").read_text(encoding="utf-8")) == {"version": 3, "content_language": "en"}
    assert not (mem / "esquema.json").exists()


def test_criterio_7_memoria_v2_con_esquema_json_existente_no_se_borra(srv, proyecto):
    mem = proyecto["mem"]
    centinela = mem / "esquema.json"
    contenido = '{"version": 2}\n'
    centinela.write_text(contenido, encoding="utf-8")
    srv.get_context(project="demo")
    srv.propose_decision(project="demo", title="A", decision="d", rationale="r")
    srv._inicializar_memoria("demo")
    assert centinela.is_file() and centinela.read_text(encoding="utf-8") == contenido


# ───────────────────────── resolución 4: es_copia_de_trabajo sin servidor.py ─────────────────────────

def test_es_copia_de_trabajo_detecta_por_pyproject_e_init(tmp_path):
    copia = tmp_path / "repo"
    (copia / "ratifact").mkdir(parents=True)
    (copia / "ratifact" / "__init__.py").write_text('__version__ = "1.0.13"\n', encoding="utf-8")
    (copia / "pyproject.toml").write_text('[project]\nname = "ratifact"\n', encoding="utf-8")
    assert rutas.es_copia_de_trabajo(copia / "ratifact") is True

    # Sin ratifact/__init__.py
    sin_init = tmp_path / "sin_init"
    (sin_init / "ratifact").mkdir(parents=True)
    (sin_init / "pyproject.toml").write_text('[project]\nname = "ratifact"\n', encoding="utf-8")
    assert rutas.es_copia_de_trabajo(sin_init / "ratifact") is False

    # Otro proyecto en pyproject.toml
    otro = tmp_path / "otro"
    (otro / "ratifact").mkdir(parents=True)
    (otro / "ratifact" / "__init__.py").write_text("", encoding="utf-8")
    (otro / "pyproject.toml").write_text('[project]\nname = "otra-cosa"\n', encoding="utf-8")
    assert rutas.es_copia_de_trabajo(otro / "ratifact") is False

    # Instalación fija (site-packages sin pyproject.toml)
    instalado = tmp_path / "site-packages" / "ratifact"
    instalado.mkdir(parents=True)
    (instalado / "__init__.py").write_text("", encoding="utf-8")
    assert rutas.es_copia_de_trabajo(instalado) is False


def test_es_copia_de_trabajo_regex_multilinea(tmp_path):
    """Detección con regex multilínea sobre pyproject.toml (sin parser TOML): ramas True y False."""
    comillas_simples = tmp_path / "simples"
    (comillas_simples / "ratifact").mkdir(parents=True)
    (comillas_simples / "ratifact" / "__init__.py").write_text("", encoding="utf-8")
    (comillas_simples / "pyproject.toml").write_text("[project]\nname = 'ratifact'  # ok\n", encoding="utf-8")
    assert rutas.es_copia_de_trabajo(comillas_simples / "ratifact") is True

    # Comillas mezcladas o nombre distinto no coinciden
    invalido = tmp_path / "invalido"
    (invalido / "ratifact").mkdir(parents=True)
    (invalido / "ratifact" / "__init__.py").write_text("", encoding="utf-8")
    (invalido / "pyproject.toml").write_text('[project]\nname = "ratifact-extra"\n', encoding="utf-8")
    assert rutas.es_copia_de_trabajo(invalido / "ratifact") is False

    (invalido / "pyproject.toml").write_text('[project]\nname = "ratifact\'\n', encoding="utf-8")
    assert rutas.es_copia_de_trabajo(invalido / "ratifact") is False

    # pyproject.toml binario / no UTF-8 devuelve False sin romper
    (invalido / "pyproject.toml").write_bytes(b"\xff\xfe\x00")
    assert rutas.es_copia_de_trabajo(invalido / "ratifact") is False


# ───────────────────────── criterios 22 y 23: transición 1.0.x → 1.1 con config vieja ─────────────────────────

def _home_solo_config_vieja(entorno, monkeypatch):
    home = entorno["tmp"] / "home"
    home.mkdir()
    base = home / "Projects"
    base.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    for s in ("CONFIG", "LOG", "BASE"):
        monkeypatch.delenv(f"RATIFACT_{s}", raising=False)
        monkeypatch.delenv(f"MEMORIA_PROYECTOS_{s}", raising=False)

    repo = crear_repo(base / "demo" / "codigo")
    mem = base / ".memorias" / "demo"
    crear_memoria_v1(mem)
    vieja = home / ".config" / "memoria-proyectos" / "projects.json"
    vieja.parent.mkdir(parents=True)
    datos_viejos = {
        "demo": {
            "ruta": str(repo),
            "memoria": str(mem),
            "escritura": [".project", "docs"],
            "pruebas": "pytest",
        }
    }
    vieja.write_text(json.dumps(datos_viejos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    nueva = home / ".config" / "ratifact" / "projects.json"
    return {"home": home, "base": base, "repo": repo, "mem": mem, "vieja": vieja, "nueva": nueva}


def test_criterio_22_upgrade_migra_config_vieja_sin_reintroducir_caida(entorno, monkeypatch, capsys):
    esc = _home_solo_config_vieja(entorno, monkeypatch)
    sin_log = entorno["tmp"] / "sin-log.jsonl"
    original_vieja = esc["vieja"].read_bytes()

    # _ruta_config() nunca cae en la configuración vieja
    assert config._ruta_config() == esc["nueva"]

    # ratifact upgrade --apply localiza la config vieja explícitamente y migra los proyectos a la nueva
    codigo = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=sin_log)
    salida = capsys.readouterr().out
    assert codigo == 0, salida
    assert esc["nueva"].is_file()
    esperado = {
        "demo": {
            "path": str(esc["repo"]),
            "memory": str(esc["base"] / ".ratifact" / "demo"),
            "writable": [".project", "docs"],
            "tests": "pytest",
        }
    }
    assert json.loads(esc["nueva"].read_text(encoding="utf-8")) == esperado
    assert not esc["vieja"].exists()
    assert rutas.respaldo(esc["vieja"]).read_bytes() == original_vieja


def test_criterio_23_servidor_y_doctor_avisan_config_vieja_sin_usarla(entorno, monkeypatch, capsys):
    esc = _home_solo_config_vieja(entorno, monkeypatch)
    sin_log = entorno["tmp"] / "sin-log.jsonl"
    monkeypatch.setattr("shutil.which", lambda *_a, **_k: None)
    instalado = entorno["tmp"] / "site-packages" / "ratifact"
    instalado.mkdir(parents=True)

    indicacion = (f"pre-1.1 configuration found at {esc['vieja']} (ignored since 1.1): "
                  "run `ratifact upgrade` to migrate it")
    esperada_stderr = f"ratifact: {indicacion}."

    # (a) Servidor: emite exactamente una vez en stderr y no usa la configuración vieja como fuente de proyectos
    srv = recargar_servidor()
    err = capsys.readouterr().err
    assert err.splitlines().count(esperada_stderr) == 1, err
    assert config._ruta_config() == esc["nueva"]
    assert capsys.readouterr().err == ""
    assert config.CONFIG == esc["nueva"]
    salida_proyectos = srv.list_projects()
    assert salida_proyectos == f"ERROR: Configuration file {esc['nueva']} does not exist."
    assert "demo" not in salida_proyectos

    # (b) doctor: lista esa misma indicación en "Pending actions" y tampoco usa la configuración vieja
    codigo = doctor.main(procesos=lambda: [], paquete=instalado, log_viejo=sin_log)
    salida = capsys.readouterr().out
    assert codigo == 1, salida
    assert f"Configuration: {esc['nueva']} (from default)" in salida
    assert "Projects:" not in salida and "demo" not in salida
    pendientes = salida.split("Pending actions:\n", 1)[1]
    assert f"  - {indicacion}" in pendientes.splitlines(), salida

    # Con la configuración nueva presente (incluso si la vieja sigue ahí): no hay línea en stderr ni en doctor
    esc["nueva"].parent.mkdir(parents=True)
    esc["nueva"].write_text("{}\n", encoding="utf-8")
    srv2 = recargar_servidor()
    err2 = capsys.readouterr().err
    assert indicacion not in err2 and err2 == "", err2
    assert srv2.list_projects() == "(no projects)"

    codigo2 = doctor.main(procesos=lambda: [], paquete=instalado, log_viejo=sin_log)
    salida2 = capsys.readouterr().out
    assert codigo2 == 0, salida2
    assert indicacion not in salida2
    assert "Pending actions: none" in salida2
    assert "demo" not in salida2
