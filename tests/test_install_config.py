"""`ratifact install` and `install --apply` with invalid, non-object, unreadable or symlink-broken projects.json
(in both default path and RATIFACT_CONFIG), with missing RATIFACT_CONFIG (end-to-end flow), and from scratch / `{}`.
Kept separate from tests/test_install.py so that file does not grow."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import crear_repo, recargar_servidor
from test_install import EXE, casa, instalar, paquete  # noqa: F401
from test_textos_sin_adr import sin_citas, sin_espanol


def _preparar_cliente_pi(casa: Path) -> Path:
    pi = casa / ".pi" / "agent" / "mcp.json"
    pi.parent.mkdir(parents=True, exist_ok=True)
    pi.write_text(json.dumps({"mcpServers": {"engram": {"command": "engram"}}}, indent=2) + "\n", encoding="utf-8")
    return pi


def _preparar_config_invalida(casa: Path, monkeypatch, donde: str, fallo: str) -> tuple[Path, bytes | None]:
    if donde == "default":
        monkeypatch.delenv("RATIFACT_CONFIG", raising=False)
        cfg = casa / ".config" / "ratifact" / "projects.json"
    else:
        cfg = casa / "externa" / "projects.json"
        monkeypatch.setenv("RATIFACT_CONFIG", str(cfg))
    cfg.parent.mkdir(parents=True, exist_ok=True)
    if fallo == "invalid_json":
        cfg.write_text('{"a": [}', encoding="utf-8")
        return cfg, cfg.read_bytes()
    if fallo == "empty_file":
        cfg.write_text("", encoding="utf-8")
        return cfg, cfg.read_bytes()
    if fallo == "non_object_list":
        cfg.write_text("[1, 2, 3]\n", encoding="utf-8")
        return cfg, cfg.read_bytes()
    if fallo == "non_object_str":
        cfg.write_text('"solo texto"\n', encoding="utf-8")
        return cfg, cfg.read_bytes()
    if fallo == "bad_utf8":
        cfg.write_bytes(b"\xff\xfe\x00\x01")
        return cfg, cfg.read_bytes()
    if fallo == "unreadable":
        cfg.write_text("{}\n", encoding="utf-8")
        os.chmod(cfg, 0)
        if os.access(cfg, os.R_OK):
            pytest.skip("permissions do not block reading (root)")
        return cfg, None
    if fallo == "directory":
        cfg.mkdir()
        return cfg, None
    if fallo == "broken_symlink":
        cfg.symlink_to(casa / "no-existe" / "projects.json")
        return cfg, None
    if fallo == "circular_symlink":
        cfg.symlink_to(cfg.name)
        return cfg, None
    raise AssertionError(fallo)


# ───────────────────────── AC 7: invalid / non-object / unreadable projects.json ─────────────────────────

@pytest.mark.parametrize("donde", ["default", "env"])
@pytest.mark.parametrize("fallo,pista", [
    ("invalid_json", "not valid JSON"),
    ("empty_file", "not valid JSON"),
    ("non_object_list", "does not contain a JSON object"),
    ("non_object_str", "does not contain a JSON object"),
    ("bad_utf8", "not valid UTF-8"),
    ("unreadable", "could not be read"),
    ("directory", "is a directory"),
    ("broken_symlink", "is broken"),
    ("circular_symlink", "is circular"),
])
def test_install_config_invalida_informa_y_sale_con_1(casa, paquete, monkeypatch, capsys, donde, fallo, pista):
    pi = _preparar_cliente_pi(casa)
    cfg, bytes_antes = _preparar_config_invalida(casa, monkeypatch, donde, fallo)
    try:
        # Dry run
        rc_plan, out_plan = instalar(capsys, paquete, aplicar=False)
        assert rc_plan == 1, out_plan
        assert str(cfg) in out_plan and pista in out_plan, out_plan
        assert "Nothing to do" not in out_plan and "(no registered projects)" not in out_plan
        assert "CLAUDE.md/AGENTS.md" in out_plan
        assert sin_citas(out_plan) == [] and sin_espanol(out_plan) == []

        # --apply configures clients & /run-task links anyway, leaves config untouched, reports skipped project blocks
        rc_apply, out_apply = instalar(capsys, paquete, aplicar=True)
        assert rc_apply == 1, out_apply
        assert str(cfg) in out_apply and pista in out_apply, out_apply
        assert "Nothing to do" not in out_apply and "(no registered projects)" not in out_apply
        assert "CLAUDE.md/AGENTS.md" in out_apply and "Failed (left untouched):" in out_apply
        assert sin_citas(out_apply) == [] and sin_espanol(out_apply) == []

        # Client and /run-task link were configured despite broken projects.json
        assert "ratifact" in json.loads(pi.read_text(encoding="utf-8"))["mcpServers"]
        assert (casa / ".pi" / "agent" / "prompts" / "run-task.md").is_symlink()

        # projects.json was NOT modified
        if bytes_antes is not None:
            assert cfg.read_bytes() == bytes_antes
        elif fallo in ("broken_symlink", "circular_symlink"):
            assert cfg.is_symlink() and not (casa / "no-existe" / "projects.json").exists()
        elif fallo == "directory":
            assert cfg.is_dir()

        # Second dry run / apply when all clients are already configured STILL exits 1 and never says Nothing to do
        rc2, out2 = instalar(capsys, paquete, aplicar=False)
        assert rc2 == 1 and "Nothing to do" not in out2 and "(no registered projects)" not in out2, out2
        assert str(cfg) in out2 and pista in out2
    finally:
        if fallo == "unreadable" and cfg.exists():
            os.chmod(cfg, 0o644)


# ───────────────────────── AC 8: missing RATIFACT_CONFIG is not an error + full flow ─────────────────────────

def test_install_con_ratifact_config_ausente_informa_y_flujo_completo(casa, paquete, monkeypatch, capsys):
    pi = _preparar_cliente_pi(casa)
    cfg = casa / "personal" / "projects.json"
    monkeypatch.setenv("RATIFACT_CONFIG", str(cfg))

    # Dry run: mentions file does not exist yet and first register_project creates it; exit code 0
    rc_plan, out_plan = instalar(capsys, paquete, aplicar=False)
    assert rc_plan == 0, out_plan
    assert str(cfg) in out_plan and "does not exist yet" in out_plan and "register_project" in out_plan
    assert not cfg.exists()
    assert sin_citas(out_plan) == [] and sin_espanol(out_plan) == []

    # --apply configures client + link, does NOT create RATIFACT_CONFIG file, exits 0
    rc_apply, out_apply = instalar(capsys, paquete, aplicar=True)
    assert rc_apply == 0, out_apply
    assert str(cfg) in out_apply and "does not exist yet" in out_apply and "register_project" in out_apply
    assert not cfg.exists()
    assert "ratifact" in json.loads(pi.read_text(encoding="utf-8"))["mcpServers"]
    assert (casa / ".pi" / "agent" / "prompts" / "run-task.md").is_symlink()

    # Second run (everything installed, RATIFACT_CONFIG still absent): exit code 0, still informs
    rc2, out2 = instalar(capsys, paquete, aplicar=False)
    assert rc2 == 0 and "does not exist yet" in out2 and "register_project" in out2, out2

    # End-to-end: register_project with RATIFACT_CONFIG creates it, list_projects shows it
    srv = recargar_servidor()
    repo = crear_repo(casa / "Projects" / "nuevo")
    resp = srv.register_project(name="nuevo", path=str(repo))
    assert not resp.startswith("ERROR"), resp
    assert cfg.is_file()
    assert "- nuevo:" in srv.list_projects()


# ───────────────────────── AC 9: fresh install from scratch & valid {} ─────────────────────────

def test_install_desde_cero_y_objeto_vacio_sin_errores(casa, paquete, monkeypatch, capsys):
    defecto = casa / ".config" / "ratifact" / "projects.json"
    rc, out = instalar(capsys, paquete, aplicar=True)
    assert rc == 0 and defecto.is_file() and json.loads(defecto.read_text(encoding="utf-8")) == {}, out
    assert "Configuration: error" not in out

    # Valid `{}` in default path: no error, Nothing to do, exit 0
    rc_def, out_def = instalar(capsys, paquete, aplicar=False)
    assert rc_def == 0 and "Nothing to do: everything is already installed." in out_def, out_def
    assert "Configuration: error" not in out_def

    # Valid `{}` in RATIFACT_CONFIG: no error, exit 0
    externa = casa / "vacia" / "projects.json"
    externa.parent.mkdir(parents=True)
    externa.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("RATIFACT_CONFIG", str(externa))
    rc_env, out_env = instalar(capsys, paquete, aplicar=False)
    assert rc_env == 0 and "Nothing to do: everything is already installed." in out_env, out_env
    assert "Configuration: error" not in out_env
    assert "does not exist yet" not in out_env
