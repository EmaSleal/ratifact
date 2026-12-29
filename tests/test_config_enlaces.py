"""Symlink preservation for projects.json across register_project, update_project and ratifact upgrade,
plus relative/chained/broken/circular symlinks, permission preservation, memory _escribir_atomico invariance,
and docs/upgrade-v1.md alignment with post-1.1 config resolution."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from conftest import RAIZ_REPO, crear_repo, recargar_servidor
from test_textos_sin_adr import sin_citas, sin_espanol
from test_upgrade import arbol, correr, hogar, vieja  # noqa: F401,F811


def _crear_enlace_config(casa: Path, monkeypatch, modo: str, datos: dict, perm: int | None = None) -> tuple[Path, Path]:
    """Creates a real projects.json under dotfiles/ and symlinks it at default or RATIFACT_CONFIG."""
    real = casa / "dotfiles" / "projects.json"
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if perm is not None:
        os.chmod(real, perm)
    if modo == "default":
        monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
        enlace = casa / ".config" / "ratifact" / "projects.json"
    else:
        enlace = casa / "custom" / "projects.json"
        monkeypatch.setenv("RATIFACT_CONFIG", str(enlace))
    enlace.parent.mkdir(parents=True, exist_ok=True)
    enlace.symlink_to(real)
    return enlace, real


# ───────────────────────── AC 1: register_project & update_project keep symlinks ─────────────────────────

@pytest.mark.parametrize("modo", ["default", "env"])
def test_register_y_update_conservan_enlace_y_actualizan_destino(hogar, entorno, monkeypatch, modo):
    enlace, real = _crear_enlace_config(hogar, monkeypatch, modo, {})
    srv = recargar_servidor()
    repo1 = crear_repo(entorno["base"] / "alfa" / "codigo")
    out = srv.register_project(name="alfa", path=str(repo1))
    assert not out.startswith("ERROR"), out
    assert enlace.is_symlink() and Path(os.readlink(enlace)) == real
    assert "alfa" in json.loads(real.read_text(encoding="utf-8"))
    assert "- alfa:" in srv.list_projects()

    repo2 = crear_repo(entorno["base"] / "alfa-movido" / "codigo")
    out2 = srv.update_project(name="alfa", path=str(repo2), tests="pytest -q")
    assert not out2.startswith("ERROR"), out2
    assert enlace.is_symlink() and Path(os.readlink(enlace)) == real
    datos = json.loads(real.read_text(encoding="utf-8"))
    assert datos["alfa"]["path"] == str(repo2.resolve()) and datos["alfa"]["tests"] == "pytest -q"
    assert str(repo2.resolve()) in srv.list_projects()


# ───────────────────────── AC 2: register_project rollback keeps symlink & exact content ─────────────────────────

@pytest.mark.parametrize("modo", ["default", "env"])
def test_register_project_rollback_conserva_enlace_y_contenido(hogar, entorno, monkeypatch, modo):
    inicial = {"previo": {"path": "/tmp/x", "memory": str(entorno["base"] / ".ratifact" / "previo")}}
    enlace, real = _crear_enlace_config(hogar, monkeypatch, modo, inicial, perm=0o640)
    # Write CRLF line endings to verify byte-exact rollback without newline normalization.
    real.write_bytes((json.dumps(inicial, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8"))
    os.chmod(real, 0o640)
    antes = real.read_bytes()
    assert b"\r\n" in antes
    srv = recargar_servidor()
    from ratifact.herramientas import proyectos as mod_proyectos
    monkeypatch.setattr(mod_proyectos, "_inicializar_memoria", lambda _p: "ERROR: simulated init failure")

    repo = crear_repo(entorno["base"] / "falla" / "codigo")
    out = srv.register_project(name="falla", path=str(repo))
    assert out.startswith("ERROR:") and "reverted" in out, out
    assert sin_citas(out) == []
    assert enlace.is_symlink() and Path(os.readlink(enlace)) == real
    assert real.read_bytes() == antes
    assert stat.S_IMODE(real.stat().st_mode) == 0o640


# ───────────────────────── AC 3(a) & 3(b): upgrade --apply + rollback with symlinks ─────────────────────────

def _preparar_upgrade_espanol(hogar, entorno, monkeypatch, modo: str, tipo_enlace: str = "abs",
                              perm: int | None = None, respaldo_previo: bool = False):
    base = entorno["base"]
    repo = crear_repo(base / "uno" / "codigo")
    mem_vieja = base / ".memorias" / "uno"
    mem_vieja.mkdir(parents=True)
    # Minimal initialized v2 memory in .memorias/ so upgrade moves it + rewrites Spanish keys
    (mem_vieja / "schema.json").write_text('{"version": 2, "content_language": "en"}\n', encoding="utf-8")
    (mem_vieja / "INDEX.md").write_text("# uno\n", encoding="utf-8")
    (mem_vieja / "decisions").mkdir()
    (mem_vieja / "pending").mkdir()
    import subprocess
    subprocess.run(["git", "init", "-q", "-b", "main", str(mem_vieja)], check=True)
    subprocess.run(["git", "-C", str(mem_vieja), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(mem_vieja), "commit", "-q", "-m", "init"], check=True)
    datos_es = {
        "uno": {
            "ruta": str(repo),
            "memoria": str(mem_vieja),
            "escritura": [".project", "docs"],
            "pruebas": "pytest",
        }
    }
    real = hogar / "dotfiles" / "projects.json"
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text(json.dumps(datos_es, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if perm is not None:
        os.chmod(real, perm)
    if modo == "default":
        monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
        enlace = hogar / ".config" / "ratifact" / "projects.json"
    else:
        enlace = hogar / "custom" / "projects.json"
        monkeypatch.setenv("RATIFACT_CONFIG", str(enlace))
    enlace.parent.mkdir(parents=True, exist_ok=True)
    if tipo_enlace == "abs":
        enlace.symlink_to(real)
    elif tipo_enlace == "rel":
        enlace.symlink_to(os.path.relpath(real, enlace.parent))
    elif tipo_enlace == "chain":
        medio = hogar / "mid" / "link.json"
        medio.parent.mkdir(parents=True, exist_ok=True)
        medio.symlink_to(os.path.relpath(real, medio.parent))
        enlace.symlink_to(medio)
    if respaldo_previo:
        (enlace.with_name("projects.json.bak-v1")).symlink_to(hogar / "missing-old-backup")
    return enlace, real, mem_vieja


@pytest.mark.parametrize("tipo_enlace", ["abs", "rel", "chain"])
@pytest.mark.parametrize("respaldo_previo", [False, True])
def test_upgrade_3a_default_enlazada_conserva_enlace_y_respaldo(hogar, entorno, monkeypatch, capsys,
                                                               tipo_enlace, respaldo_previo):
    from ratifact import upgrade
    enlace, real, _ = _preparar_upgrade_espanol(hogar, entorno, monkeypatch, "default", tipo_enlace,
                                                perm=0o640, respaldo_previo=respaldo_previo)
    original = real.read_bytes()
    bak_esperado = enlace.with_name("projects.json.bak-v1-2" if respaldo_previo else "projects.json.bak-v1")
    rc_plan = upgrade.main(aplicar=False, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out_plan = capsys.readouterr().out
    assert rc_plan == 0 and bak_esperado.name in out_plan and sin_citas(out_plan) == [] and sin_espanol(out_plan) == []

    rc = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 0 and str(bak_esperado) in out and sin_citas(out) == [] and sin_espanol(out) == [], out
    assert enlace.is_symlink() and enlace.resolve() == real.resolve()
    assert stat.S_IMODE(real.stat().st_mode) == 0o640
    datos = json.loads(real.read_text(encoding="utf-8"))
    assert set(datos["uno"]) == {"path", "memory", "writable", "tests"}
    assert bak_esperado.is_file() and not bak_esperado.is_symlink() and bak_esperado.read_bytes() == original


def test_upgrade_3a_rollback_conserva_enlace_y_contenido(hogar, entorno, monkeypatch, capsys):
    from ratifact import upgrade, upgrade_aplicar
    enlace, real, mem_vieja = _preparar_upgrade_espanol(hogar, entorno, monkeypatch, "default", perm=0o600)
    original = real.read_bytes()

    def falla(destino, datos):
        destino.write_text("{broken", encoding="utf-8")
        raise OSError("simulated failure")

    monkeypatch.setattr(upgrade_aplicar, "_escribir_config", falla)
    rc = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 1 and "step 3" in out and "Reverted:" in out, out
    assert enlace.is_symlink() and enlace.resolve() == real.resolve()
    assert real.read_bytes() == original
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert not list(enlace.parent.glob("*.bak-v1*"))
    assert mem_vieja.is_dir() and not (entorno["base"] / ".ratifact" / "uno").exists()


@pytest.mark.parametrize("tipo_enlace", ["abs", "rel", "chain"])
@pytest.mark.parametrize("respaldo_previo", [False, True])
def test_upgrade_3b_env_enlazada_no_modifica_real_y_mensajes_exactos(hogar, entorno, monkeypatch, capsys,
                                                                     tipo_enlace, respaldo_previo):
    from ratifact import upgrade
    enlace, real, _ = _preparar_upgrade_espanol(hogar, entorno, monkeypatch, "env", tipo_enlace,
                                                perm=0o640, respaldo_previo=respaldo_previo)
    original = real.read_bytes()
    objetivo_link = os.readlink(enlace)
    nueva = hogar / ".config" / "ratifact" / "projects.json"
    bak_esperado = enlace.with_name("projects.json.bak-v1-2" if respaldo_previo else "projects.json.bak-v1")

    rc_plan = upgrade.main(aplicar=False, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out_plan = capsys.readouterr().out
    assert rc_plan == 0 and f"rename symlink {enlace} to {bak_esperado.name}" in out_plan, out_plan
    assert "copy" not in out_plan.lower().split("3. write")[1].splitlines()[0]
    assert sin_citas(out_plan) == [] and sin_espanol(out_plan) == []

    rc = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 0 and f"renamed symlink {enlace} → {bak_esperado}" in out, out
    assert "copy" not in out.split("Done:")[1].lower()
    assert "remove RATIFACT_CONFIG" in out
    assert sin_citas(out) == [] and sin_espanol(out) == []

    # Real target untouched, backup is the renamed symlink, default file has English keys.
    assert real.read_bytes() == original and stat.S_IMODE(real.stat().st_mode) == 0o640
    assert not enlace.exists() and not enlace.is_symlink()
    assert bak_esperado.is_symlink() and os.readlink(bak_esperado) == objetivo_link
    assert bak_esperado.resolve() == real.resolve()
    assert nueva.is_file() and not nueva.is_symlink()
    assert set(json.loads(nueva.read_text(encoding="utf-8"))["uno"]) == {"path", "memory", "writable", "tests"}


def test_upgrade_3b_rollback_deja_enlace_y_real_intactos(hogar, entorno, monkeypatch, capsys):
    from ratifact import upgrade, upgrade_aplicar
    enlace, real, mem_vieja = _preparar_upgrade_espanol(hogar, entorno, monkeypatch, "env", "rel")
    original = real.read_bytes()
    objetivo_link = os.readlink(enlace)
    nueva = hogar / ".config" / "ratifact" / "projects.json"

    def falla_rename(src, dst):
        if Path(src) == enlace:
            raise OSError("rename blocked")
        return os.rename(src, dst)

    monkeypatch.setattr(upgrade_aplicar.os, "rename", falla_rename)
    rc = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 1 and "Reverted:" in out, out
    assert enlace.is_symlink() and os.readlink(enlace) == objetivo_link
    assert real.read_bytes() == original
    assert not nueva.exists()
    assert mem_vieja.is_dir() and not (entorno["base"] / ".ratifact" / "uno").exists()


def test_upgrade_con_enlace_en_env_ya_al_dia_no_toca_nada(hogar, entorno, monkeypatch, capsys):
    """ADR-080: an up-to-date RATIFACT_CONFIG symlink (English keys, .ratifact/) is left untouched by upgrade."""
    from ratifact import upgrade
    enlace, real = _crear_enlace_config(hogar, monkeypatch, "env", {})
    srv = recargar_servidor()
    repo = crear_repo(entorno["base"] / "aldia" / "codigo")
    assert not srv.register_project(name="aldia", path=str(repo)).startswith("ERROR")
    antes = real.read_bytes()
    objetivo = os.readlink(enlace)
    rc = upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 0 and "Nothing to do: everything is already upgraded." in out, out
    assert enlace.is_symlink() and os.readlink(enlace) == objetivo
    assert real.read_bytes() == antes
    assert not (hogar / ".config" / "ratifact" / "projects.json").exists()


def test_upgrade_enlace_roto_en_ruta_por_defecto_no_cae_en_config_vieja(hogar, entorno, monkeypatch, capsys):
    """A broken symlink at ~/.config/ratifact/projects.json gives a clear error even if config_vieja exists."""
    from ratifact import upgrade
    monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
    vieja_cfg = hogar / ".config" / "memoria-proyectos" / "projects.json"
    vieja_cfg.parent.mkdir(parents=True, exist_ok=True)
    vieja_cfg.write_text('{"viejo": {"ruta": "/tmp/x"}}\n', encoding="utf-8")
    defecto = hogar / ".config" / "ratifact" / "projects.json"
    defecto.parent.mkdir(parents=True, exist_ok=True)
    objetivo = hogar / "faltante" / "projects.json"
    defecto.symlink_to(objetivo)
    rc = upgrade.main(aplicar=False, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 1 and str(defecto) in out and str(objetivo) in out and "is broken" in out, out
    assert defecto.is_symlink() and not objetivo.exists()


# ───────────────────────── AC 4: relative, chained, broken and circular symlinks ─────────────────────────

@pytest.mark.parametrize("tipo", ["rel", "chain"])
def test_enlaces_relativos_y_encadenados_en_register_y_update(hogar, entorno, monkeypatch, tipo):
    real = hogar / "dotfiles" / "nested" / "projects.json"
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text("{}\n", encoding="utf-8")
    enlace = hogar / "cfg" / "projects.json"
    enlace.parent.mkdir(parents=True, exist_ok=True)
    if tipo == "rel":
        enlace.symlink_to(os.path.relpath(real, enlace.parent))
    else:
        medio = hogar / "mid" / "p.json"
        medio.parent.mkdir(parents=True, exist_ok=True)
        medio.symlink_to(os.path.relpath(real, medio.parent))
        enlace.symlink_to(os.path.relpath(medio, enlace.parent))
    objetivo_original = os.readlink(enlace)
    monkeypatch.setenv("RATIFACT_CONFIG", str(enlace))
    srv = recargar_servidor()
    repo = crear_repo(entorno["base"] / "beta" / "codigo")
    assert not srv.register_project(name="beta", path=str(repo)).startswith("ERROR")
    assert enlace.is_symlink() and os.readlink(enlace) == objetivo_original
    assert "beta" in json.loads(real.read_text(encoding="utf-8"))
    assert not srv.update_project(name="beta", tests="make test").startswith("ERROR")
    assert enlace.is_symlink() and os.readlink(enlace) == objetivo_original
    assert json.loads(real.read_text(encoding="utf-8"))["beta"]["tests"] == "make test"
    assert "- beta:" in srv.list_projects()


@pytest.mark.parametrize("caso", ["broken_abs", "broken_rel", "broken_chain", "loop_self", "loop_pair", "to_dir"])
def test_enlaces_rotos_y_circulares_dan_error_claro_sin_reemplazar(hogar, entorno, monkeypatch, capsys, caso):
    enlace = hogar / "cfg" / "projects.json"
    enlace.parent.mkdir(parents=True, exist_ok=True)
    objetivo_ausente = hogar / "missing" / "real.json"
    if caso == "broken_abs":
        enlace.symlink_to(objetivo_ausente)
    elif caso == "broken_rel":
        enlace.symlink_to("../missing/real.json")
    elif caso == "broken_chain":
        medio = hogar / "mid" / "m.json"
        medio.parent.mkdir(parents=True, exist_ok=True)
        medio.symlink_to(objetivo_ausente)
        enlace.symlink_to(medio)
    elif caso == "loop_self":
        enlace.symlink_to(enlace.name)
    elif caso == "loop_pair":
        otro = hogar / "cfg" / "otro.json"
        enlace.symlink_to(otro)
        otro.symlink_to(enlace)
    else:
        carpeta = hogar / "una_carpeta"
        carpeta.mkdir()
        enlace.symlink_to(carpeta)
    objetivo = os.readlink(enlace)
    monkeypatch.setenv("RATIFACT_CONFIG", str(enlace))
    srv = recargar_servidor()
    repo = crear_repo(entorno["base"] / "gamma" / "codigo")

    for resp in (srv.list_projects(),
                 srv.register_project(name="gamma", path=str(repo)),
                 srv.update_project(name="gamma", tests="pytest")):
        assert resp.startswith("ERROR:") and "ERROR (internal)" not in resp, resp
        assert str(enlace) in resp and objetivo in resp, resp
        assert sin_citas(resp) == []

    from ratifact import upgrade
    rc = upgrade.main(aplicar=False, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log")
    out = capsys.readouterr().out
    assert rc == 1 and str(enlace) in out and objetivo in out and sin_citas(out) == [], out
    assert enlace.is_symlink() and os.readlink(enlace) == objetivo
    assert not objetivo_ausente.exists()


# ───────────────────────── AC 5: _escribir_atomico unchanged for memory records ─────────────────────────

def test_escribir_atomico_de_memorias_sin_cambios(srv, proyecto, tmp_path):
    """Writing a memory record still uses _escribir_atomico (replaces symlink directly, same as on main)."""
    from ratifact.registros import _escribir_atomico, _escribir_registro
    externo = tmp_path / "externo.md"
    externo.write_text("original\n", encoding="utf-8")
    registro = proyecto["mem"] / "decisions" / "ADR-999-prueba.md"
    registro.symlink_to(externo)
    _escribir_registro(registro, {"id": "ADR-999", "title": "T", "status": "proposed"}, "body")
    assert not registro.is_symlink() and registro.is_file()
    assert externo.read_text(encoding="utf-8") == "original\n"
    otro = tmp_path / "normal.txt"
    _escribir_atomico(otro, "contenido\n")
    assert otro.read_text(encoding="utf-8") == "contenido\n"


# ───────────────────────── AC 6: permissions (normal matches main; symlink preserved) ─────────────────────────

def test_permisos_archivo_normal_y_enlazado(hogar, entorno, monkeypatch, capsys):
    # Expected default mode for a brand-new file created with write_text (same as main's _escribir_atomico).
    sonda = entorno["tmp"] / "sonda.txt"
    sonda.write_text("x", encoding="utf-8")
    esperado_nuevo = stat.S_IMODE(sonda.stat().st_mode)

    # Normal brand-new projects.json created by register_project
    normal = hogar / "normal" / "projects.json"
    monkeypatch.setenv("RATIFACT_CONFIG", str(normal))
    srv = recargar_servidor()
    repo = crear_repo(entorno["base"] / "norm" / "codigo")
    assert not srv.register_project(name="norm", path=str(repo)).startswith("ERROR")
    assert stat.S_IMODE(normal.stat().st_mode) == esperado_nuevo
    assert not srv.update_project(name="norm", tests="pytest").startswith("ERROR")
    assert stat.S_IMODE(normal.stat().st_mode) == esperado_nuevo

    # Normal brand-new default projects.json created by upgrade (moving from Spanish normal file)
    datos = json.loads(normal.read_text(encoding="utf-8"))
    datos["norm"] = {"ruta": datos["norm"]["path"], "memoria": datos["norm"]["memory"],
                     "escritura": [".project", "docs"], "pruebas": "pytest"}
    normal.write_text(json.dumps(datos, indent=2) + "\n", encoding="utf-8")
    from ratifact import upgrade
    assert upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=entorno["tmp"] / "no-log") == 0
    capsys.readouterr()
    nueva = hogar / ".config" / "ratifact" / "projects.json"
    assert stat.S_IMODE(nueva.stat().st_mode) == esperado_nuevo

    # Symlink target preserves custom permissions across register_project and update_project
    for perm in (0o600, 0o640, 0o644):
        real = hogar / f"perm-{oct(perm)}" / "projects.json"
        real.parent.mkdir(parents=True)
        real.write_text("{}\n", encoding="utf-8")
        os.chmod(real, perm)
        enlace = hogar / f"link-{oct(perm)}" / "projects.json"
        enlace.parent.mkdir(parents=True)
        enlace.symlink_to(real)
        monkeypatch.setenv("RATIFACT_CONFIG", str(enlace))
        srv = recargar_servidor()
        nombre = f"p{perm}"
        r = crear_repo(entorno["base"] / nombre / "codigo")
        assert not srv.register_project(name=nombre, path=str(r)).startswith("ERROR")
        assert enlace.is_symlink() and stat.S_IMODE(real.stat().st_mode) == perm
        assert not srv.update_project(name=nombre, tests="pytest").startswith("ERROR")
        assert enlace.is_symlink() and stat.S_IMODE(real.stat().st_mode) == perm


# ───────────────────────── AC 11: docs/upgrade-v1.md matches post-1.1 code ─────────────────────────

def test_docs_upgrade_v1_sin_fallback_falso_y_coincide_con_el_codigo(hogar, monkeypatch, capsys):
    doc = (RAIZ_REPO / "docs" / "upgrade-v1.md").read_text(encoding="utf-8")
    assert "if it exists, else\n`~/.config/memoria-proyectos/projects.json`" not in doc
    assert "no\nlonger falls back to `~/.config/memoria-proyectos/projects.json`" in doc or \
           "no longer falls back to `~/.config/memoria-proyectos/projects.json`" in doc

    # Execute the actual code in a temporary HOME where only ~/.config/memoria-proyectos/projects.json exists.
    monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
    monkeypatch.delenv("MEMORIA_PROYECTOS_CONFIG", raising=False)
    vieja_cfg = hogar / ".config" / "memoria-proyectos" / "projects.json"
    vieja_cfg.parent.mkdir(parents=True, exist_ok=True)
    vieja_cfg.write_text('{"viejo": {"ruta": "/tmp/x"}}\n', encoding="utf-8")

    from ratifact import config as cfg
    cfg._AVISOS_ENTORNO.clear()
    elegida = cfg._ruta_config()
    err = capsys.readouterr().err
    assert elegida == hogar / ".config" / "ratifact" / "projects.json"
    assert "ignored since 1.1" in err and "ratifact upgrade" in err
    # Second call emits no duplicate notice (one-time notice).
    assert cfg._ruta_config() == elegida
    assert capsys.readouterr().err == ""
