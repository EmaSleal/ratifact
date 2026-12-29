"""Review 1 (Criteria 15-18) for T-069 / ADR-081: terminal-RATIFACT_CONFIG warnings across all four
clients (including Claude Code with/without `claude` CLI), preserving user variables, handling absent
and empty `env` without duplicate JSON keys or TOML tables, and instructing `ratifact install --apply`
first in plan mode when the client entry is not configured yet."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from conftest import crear_repo, recargar_servidor
from test_install_env import (
    EXE,
    MODOS,
    OLD_EXE,
    ClaudeFalsoEnv,
    _doctor_clientes,
    _escribir_cliente,
    _leer_env_cliente,
    _listar_proyectos_con_entrada,
    _ruta_modo,
    _toml,
    casa,  # noqa: F401
    paquete,  # noqa: F401
)
from test_textos_sin_adr import sin_citas, sin_espanol

TITULOS = {
    "claude-desktop": "Claude Desktop",
    "claude-code-file": "Claude Code",
    "claude-code-cli": "Claude Code",
    "pi": "Pi",
    "codex": "Codex",
}


def _cargar_json_estricto(texto: str) -> dict:
    def sin_duplicados(pares: list[tuple[str, object]]) -> dict:
        out: dict = {}
        for k, v in pares:
            assert k not in out, f"duplicate JSON key: {k!r}"
            out[k] = v
        return out
    return json.loads(texto, object_pairs_hook=sin_duplicados)


def _linea_aviso(salida: str, modo: str) -> str:
    titulo = TITULOS[modo]
    lineas = [l for l in salida.splitlines() if l.startswith(f"Note: {titulo}: RATIFACT_CONFIG is set in your terminal")]
    assert len(lineas) == 1, f"expected 1 warning for {titulo}, got {lineas!r}\n--- output ---\n{salida}"
    return lineas[0]


def _seguir_aviso_json(linea: str, ruta: Path) -> None:
    """Applies the printed JSON warning literally, failing on missing or duplicate `env` keys."""
    m_en = re.search(r'add `("RATIFACT_CONFIG": [^`]+)` to `"env"` inside `mcpServers\.ratifact` in (.+)\.$', linea)
    m_nuevo = re.search(r'add `"env": \{("RATIFACT_CONFIG": [^`]+)\}` inside `mcpServers\.ratifact` in (.+)\.$', linea)
    assert (m_en is not None) ^ (m_nuevo is not None), f"unexpected JSON warning: {linea}"
    datos = _cargar_json_estricto(ruta.read_text(encoding="utf-8"))
    ent = datos["mcpServers"]["ratifact"]
    if m_en is not None:
        assert Path(m_en.group(2)) == ruta
        assert "env" in ent and isinstance(ent["env"], dict), f"warning assumed existing `env`, got {ent!r}"
        par = _cargar_json_estricto("{" + m_en.group(1) + "}")
        for k, v in par.items():
            assert k not in ent["env"], f"duplicate env key {k!r}"
            ent["env"][k] = v
    else:
        assert Path(m_nuevo.group(2)) == ruta
        assert "env" not in ent, f"warning would duplicate existing `env`: {ent!r}"
        ent["env"] = _cargar_json_estricto("{" + m_nuevo.group(1) + "}")
    nuevo = json.dumps(datos, indent=2) + "\n"
    _cargar_json_estricto(nuevo)
    ruta.write_text(nuevo, encoding="utf-8")


def _seguir_aviso_toml(linea: str, ruta: Path) -> None:
    """Applies the printed Codex TOML warning as a literal raw-text edit, then parses with tomllib."""
    texto = ruta.read_text(encoding="utf-8")
    m_nueva = re.search(r"add `(\[mcp_servers\.ratifact\.env\])` with `(RATIFACT_CONFIG = [^`]+)` to (.+)\.$", linea)
    m_tabla = re.search(r"add `(RATIFACT_CONFIG = [^`]+)` under `\[mcp_servers\.ratifact\.env\]` in (.+)\.$", linea)
    m_inline = re.search(
        r"add `(RATIFACT_CONFIG = [^`]+)` to `env = \{ \.\.\. \}` inside `\[mcp_servers\.ratifact\]` in (.+)\.$",
        linea,
    )
    m_punt = re.search(r"add `(env\.RATIFACT_CONFIG = [^`]+)` under `\[mcp_servers\.ratifact\]` in (.+)\.$", linea)
    assert sum(m is not None for m in (m_nueva, m_tabla, m_inline, m_punt)) == 1, f"unexpected TOML warning: {linea}"
    if m_nueva is not None:
        assert Path(m_nueva.group(3)) == ruta
        nuevo = texto + ("" if texto.endswith("\n") else "\n") + f"\n{m_nueva.group(1)}\n{m_nueva.group(2)}\n"
    elif m_tabla is not None:
        assert Path(m_tabla.group(2)) == ruta
        lineas = texto.splitlines(keepends=True)
        idx = next((i for i, l in enumerate(lineas) if l.strip() == "[mcp_servers.ratifact.env]"), None)
        assert idx is not None, f"no [mcp_servers.ratifact.env] table found in:\n{texto}"
        lineas.insert(idx + 1, f"{m_tabla.group(1)}\n")
        nuevo = "".join(lineas)
    elif m_inline is not None:
        assert Path(m_inline.group(2)) == ruta
        m_env = re.search(r"^(env\s*=\s*\{)([^}]*)(\})", texto, re.M)
        assert m_env is not None, f"no inline env = {{ ... }} found in:\n{texto}"
        cuerpo = m_env.group(2).strip()
        reemplazo = f"{m_env.group(1)} {cuerpo}, {m_inline.group(1)} {m_env.group(3)}" if cuerpo else (
            f"{m_env.group(1)} {m_inline.group(1)} {m_env.group(3)}"
        )
        nuevo = texto[:m_env.start()] + reemplazo + texto[m_env.end():]
    else:
        assert Path(m_punt.group(2)) == ruta
        lineas = texto.splitlines(keepends=True)
        idx = next((i for i, l in enumerate(lineas) if l.strip() == "[mcp_servers.ratifact]"), None)
        assert idx is not None, f"no [mcp_servers.ratifact] table found in:\n{texto}"
        lineas.insert(idx + 1, f"{m_punt.group(1)}\n")
        nuevo = "".join(lineas)
    _toml.loads(nuevo)                                          # fails on duplicate tables/keys or invalid TOML
    ruta.write_text(nuevo, encoding="utf-8")


def _seguir_aviso(linea: str, casa: Path, modo: str) -> None:
    ruta = _ruta_modo(casa, modo)
    if modo == "codex":
        _seguir_aviso_toml(linea, ruta)
    else:
        _seguir_aviso_json(linea, ruta)


def _preparar_proyecto_externo(casa: Path, monkeypatch) -> Path:
    cfg = casa / "externa" / "projects.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("RATIFACT_CONFIG", str(cfg))
    srv = recargar_servidor()
    assert not srv.register_project(name="demo", path=str(crear_repo(casa / "Projects/demo"))).startswith("ERROR")
    return cfg


def _correr_install(casa: Path, paquete: Path, capsys, modo: str, aplicar: bool) -> tuple[int, str, str]:
    from ratifact import instalar
    cliente_arg = "claude-code" if modo.startswith("claude-code") else modo
    cli = "/usr/bin/claude" if modo == "claude-code-cli" else None
    falso = ClaudeFalsoEnv(_ruta_modo(casa, modo)) if modo == "claude-code-cli" else None
    rc = instalar.main(aplicar=aplicar, cliente=cliente_arg, ejecutable=EXE, paquete=paquete,
                       claude=cli, correr=falso, procesos=lambda: [])
    io = capsys.readouterr()
    assert sin_citas(io.out) == [] and sin_espanol(io.out) == []
    return rc, io.out, io.err


# ───────────── Criterion 15: Claude Code edits ~/.claude.json; never `claude mcp remove` ─────────────

@pytest.mark.parametrize("modo", ("claude-code-file", "claude-code-cli"))
@pytest.mark.parametrize("estado_ini", ("sin_configurar", "vieja_con_token", "configurado_vacio", "configurado_sin_env"))
def test_criterio_15_claude_code_aviso_edita_json_sin_remove(casa, paquete, capsys, monkeypatch, modo, estado_ini):
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    ruta = _ruta_modo(casa, modo)
    if estado_ini == "sin_configurar":
        ruta.write_text("{}\n", encoding="utf-8")
    elif estado_ini == "vieja_con_token":
        _escribir_cliente(casa, modo, "memoria-proyectos", OLD_EXE, {"TOKEN": "secret-15"})
    elif estado_ini == "configurado_vacio":
        _escribir_cliente(casa, modo, "ratifact", EXE, {})
    else:
        _escribir_cliente(casa, modo, "ratifact", EXE, None)
    for aplicar in (False, True):
        rc, out, err = _correr_install(casa, paquete, capsys, modo, aplicar=aplicar)
        assert rc == 0 and "claude mcp remove" not in out and "claude mcp remove" not in err
        assert "secret-15" not in out and "secret-15" not in err
        linea = _linea_aviso(out, modo)
        assert "mcpServers.ratifact" in linea and str(ruta) in linea and str(cfg) in linea
    _, acciones = _doctor_clientes(paquete, monkeypatch, claude="/usr/bin/claude" if modo == "claude-code-cli" else None)
    assert all("claude mcp remove" not in a for a in acciones)


def test_criterio_15_proyecto_local_memoria_proyectos_conserva_su_aviso(casa, paquete, capsys, monkeypatch):
    """Pre-existing manual step for project-scoped `memoria-proyectos` stays intact."""
    _preparar_proyecto_externo(casa, monkeypatch)
    ruta = _ruta_modo(casa, "claude-code-cli")
    ruta.write_text(json.dumps({
        "mcpServers": {"ratifact": {"type": "stdio", "command": EXE, "args": ["serve"]}},
        "projects": {"/tmp/proj": {"mcpServers": {"memoria-proyectos": {"command": OLD_EXE}}}},
    }) + "\n", encoding="utf-8")
    rc, out, _ = _correr_install(casa, paquete, capsys, "claude-code-cli", aplicar=False)
    assert rc == 0
    assert "claude mcp remove memoria-proyectos --scope local" in out
    assert "claude mcp remove ratifact" not in out


# ───────────── Criterion 16: walkthrough (ii) with other var, absent env, and empty env ─────────────

@pytest.mark.parametrize("modo,inline", [
    ("claude-desktop", False),
    ("claude-code-file", False),
    ("claude-code-cli", False),
    ("pi", False),
    ("codex", False),
    ("codex", True),
])
@pytest.mark.parametrize("origen", ("configurado", "migrado"))
def test_criterio_16_recorrido_ii_con_otra_variable(casa, paquete, capsys, monkeypatch, modo, inline, origen):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    inicial = {"TOKEN": "keep-value-with spaces #1"}
    clave, cmd = ("ratifact", EXE) if origen == "configurado" else ("memoria-proyectos", OLD_EXE)
    _escribir_cliente(casa, modo, clave, cmd, inicial, codex_inline=inline)
    rc, out, err = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc == 0 and "claude mcp remove" not in out and "keep-value-with spaces #1" not in out + err
    linea = _linea_aviso(out, modo)
    assert "first run `ratifact install --apply`" not in linea
    _seguir_aviso(linea, casa, modo)
    assert _leer_env_cliente(casa, modo) == {**inicial, "RATIFACT_CONFIG": str(cfg)}
    # Second `install --apply` changes nothing and does not repeat the warning.
    antes = _ruta_modo(casa, modo).read_bytes()
    rc2, out2, _ = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc2 == 0 and "Nothing to do: everything is already installed." in out2
    assert "RATIFACT_CONFIG is set in your terminal" not in out2
    assert _ruta_modo(casa, modo).read_bytes() == antes
    assert "- demo:" in _listar_proyectos_con_entrada(casa, modo)


@pytest.mark.parametrize("modo,forma", [
    ("claude-desktop", "ausente"),
    ("claude-desktop", "vacio"),
    ("claude-desktop", "sin_configurar"),
    ("claude-code-file", "ausente"),
    ("claude-code-file", "vacio"),
    ("claude-code-file", "sin_configurar"),
    ("claude-code-cli", "ausente"),
    ("claude-code-cli", "vacio"),
    ("claude-code-cli", "sin_configurar"),
    ("pi", "ausente"),
    ("pi", "vacio"),
    ("pi", "sin_configurar"),
    ("codex", "ausente"),
    ("codex", "tabla_vacia"),
    ("codex", "inline_vacia"),
    ("codex", "punteada"),
    ("codex", "sin_configurar"),
])
def test_criterio_16_env_ausente_y_vacio_sin_duplicados(casa, paquete, capsys, monkeypatch, modo, forma):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    ruta = _ruta_modo(casa, modo)
    esperado = {"RATIFACT_CONFIG": str(cfg)}
    if forma == "sin_configurar":
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if modo.startswith("claude-code"):
            ruta.write_text("{}\n", encoding="utf-8")
    elif forma == "ausente":
        _escribir_cliente(casa, modo, "ratifact", EXE, None)
    elif forma == "vacio":
        _escribir_cliente(casa, modo, "ratifact", EXE, {})
    elif forma == "tabla_vacia":
        _escribir_cliente(casa, "codex", "ratifact", EXE, {}, codex_inline=False)
    elif forma == "inline_vacia":
        _escribir_cliente(casa, "codex", "ratifact", EXE, {}, codex_inline=True)
    elif forma == "punteada":
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(f'[mcp_servers.ratifact]\ncommand = "{EXE}"\nargs = ["serve"]\nenv.TOKEN = "dot"\n',
                        encoding="utf-8")
        esperado = {"TOKEN": "dot", "RATIFACT_CONFIG": str(cfg)}
    rc, out, _ = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc == 0 and "claude mcp remove" not in out
    if modo == "claude-code-cli" and forma == "sin_configurar":
        assert _cargar_json_estricto(ruta.read_text(encoding="utf-8"))["mcpServers"]["ratifact"]["env"] == {}
    linea = _linea_aviso(out, modo)
    assert "first run `ratifact install --apply`" not in linea
    _seguir_aviso(linea, casa, modo)
    assert _leer_env_cliente(casa, modo) == esperado
    rc2, out2, _ = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc2 == 0 and "Nothing to do: everything is already installed." in out2
    assert "RATIFACT_CONFIG is set in your terminal" not in out2
    assert "- demo:" in _listar_proyectos_con_entrada(casa, modo)


# ───────────── Criterion 17: plan mode instructs `ratifact install --apply` first ─────────────

@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("escenario", ("sin_configurar", "vieja_con_token", "vieja_solo_ignorada"))
def test_criterio_17_modo_plan_pide_apply_primero_y_funciona_en_orden(casa, paquete, capsys, monkeypatch, modo, escenario):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    ruta = _ruta_modo(casa, modo)
    if escenario == "sin_configurar":
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if modo.startswith("claude-code"):
            ruta.write_text("{}\n", encoding="utf-8")
        esperado = {"RATIFACT_CONFIG": str(cfg)}
    elif escenario == "vieja_con_token":
        _escribir_cliente(casa, modo, "memoria-proyectos", OLD_EXE, {"TOKEN": "keep-17"},
                          codex_inline=(modo == "codex"))
        esperado = {"TOKEN": "keep-17", "RATIFACT_CONFIG": str(cfg)}
    else:
        _escribir_cliente(casa, modo, "ratifact", OLD_EXE, {"MEMORIA_PROYECTOS_CONFIG": "/old/p.json"})
        esperado = {"RATIFACT_CONFIG": str(cfg)}
    # Step 0: plan mode does not touch disk and tells the user to run `ratifact install --apply` first.
    antes = ruta.read_bytes() if ruta.exists() else None
    rc_plan, out_plan, _ = _correr_install(casa, paquete, capsys, modo, aplicar=False)
    assert rc_plan == 0 and "claude mcp remove" not in out_plan
    assert (ruta.read_bytes() if ruta.exists() else None) == antes
    linea_plan = _linea_aviso(out_plan, modo)
    assert "To use it there, first run `ratifact install --apply`, then " in linea_plan
    # Step 1 (from plan warning): run `ratifact install --apply`.
    rc_apply, _, _ = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc_apply == 0
    # Step 2 (from plan warning): follow the literal edit on the post-apply file.
    _seguir_aviso(linea_plan, casa, modo)
    assert _leer_env_cliente(casa, modo) == esperado
    # Second apply is a no-op with no repeated warning, and server lists `demo`.
    rc2, out2, _ = _correr_install(casa, paquete, capsys, modo, aplicar=True)
    assert rc2 == 0 and "Nothing to do: everything is already installed." in out2
    assert "RATIFACT_CONFIG is set in your terminal" not in out2
    assert "- demo:" in _listar_proyectos_con_entrada(casa, modo)


@pytest.mark.parametrize("modo", MODOS)
def test_criterio_17_modo_plan_ya_configurado_no_pide_apply(casa, paquete, capsys, monkeypatch, modo):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    _escribir_cliente(casa, modo, "ratifact", EXE, {"TOKEN": "already"})
    rc, out, _ = _correr_install(casa, paquete, capsys, modo, aplicar=False)
    assert rc == 0 and f"{TITULOS[modo]}: configured with ratifact" in out
    linea = _linea_aviso(out, modo)
    assert "first run `ratifact install --apply`" not in linea
    _seguir_aviso(linea, casa, modo)
    assert _leer_env_cliente(casa, modo) == {"TOKEN": "already", "RATIFACT_CONFIG": str(cfg)}


# ───────────── Real `claude` CLI check in an isolated temporary HOME ─────────────

@pytest.mark.parametrize("escenario", ("sin_configurar", "vieja_con_token"))
def test_claude_real_aviso_terminal_y_seguimiento_literal(casa, paquete, capsys, monkeypatch, escenario):
    real_claude = shutil.which("claude")
    if not real_claude:
        pytest.skip("`claude` CLI not installed")
    for k in list(os.environ):
        if k.startswith("CLAUDE"):
            monkeypatch.delenv(k, raising=False)
    from ratifact import instalar
    cfg = _preparar_proyecto_externo(casa, monkeypatch)
    ruta = _ruta_modo(casa, "claude-code-cli")
    if escenario == "sin_configurar":
        ruta.write_text("{}\n", encoding="utf-8")
        esperado = {"RATIFACT_CONFIG": str(cfg)}
    else:
        _escribir_cliente(casa, "claude-code-cli", "memoria-proyectos", OLD_EXE, {"TOKEN": "real-keep"})
        esperado = {"TOKEN": "real-keep", "RATIFACT_CONFIG": str(cfg)}
    rc_plan = instalar.main(aplicar=False, cliente="claude-code", ejecutable=EXE, paquete=paquete,
                            claude=real_claude, procesos=lambda: [])
    out_plan = capsys.readouterr().out
    assert rc_plan == 0 and "claude mcp remove" not in out_plan
    linea_plan = _linea_aviso(out_plan, "claude-code-cli")
    assert "first run `ratifact install --apply`, then " in linea_plan
    rc_apply = instalar.main(aplicar=True, cliente="claude-code", ejecutable=EXE, paquete=paquete,
                             claude=real_claude, procesos=lambda: [])
    out_apply = capsys.readouterr().out
    assert rc_apply == 0 and "claude mcp remove" not in out_apply
    linea_apply = _linea_aviso(out_apply, "claude-code-cli")
    assert "first run `ratifact install --apply`" not in linea_apply
    _seguir_aviso(linea_apply, casa, "claude-code-cli")
    assert _leer_env_cliente(casa, "claude-code-cli") == esperado
    rc2 = instalar.main(aplicar=True, cliente="claude-code", ejecutable=EXE, paquete=paquete,
                        claude=real_claude, procesos=lambda: [])
    out2 = capsys.readouterr().out
    assert rc2 == 0 and "Nothing to do: everything is already installed." in out2
    assert "RATIFACT_CONFIG is set in your terminal" not in out2
    assert "- demo:" in _listar_proyectos_con_entrada(casa, "claude-code-cli")
