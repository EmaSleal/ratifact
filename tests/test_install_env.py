"""T-069 / ADR-081: `ratifact install` and `ratifact doctor` preserve user-defined `env` across all four
clients, drop ignored MEMORIA_PROYECTOS_* and stale RATIFACT_CONFIG (when default exists), never copy
terminal RATIFACT_CONFIG, never leak non-RATIFACT_CONFIG values, roll back failed `claude mcp add`, and
create backups no more open than the original."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import RAIZ_REPO, crear_repo, recargar_servidor
from test_textos_sin_adr import sin_citas, sin_espanol

EXE = "/opt/tools/bin/ratifact"
OLD_EXE = "/old/bin/ratifact"
MODOS = ("claude-desktop", "claude-code-file", "claude-code-cli", "pi", "codex")

try:
    import tomllib as _toml
except ModuleNotFoundError:
    try:
        import tomli as _toml
    except ModuleNotFoundError:
        _toml = None


@pytest.fixture
def casa(entorno, monkeypatch):
    home = entorno["tmp"] / "home"
    home.mkdir()
    for k, v in {"HOME": home, "XDG_STATE_HOME": home / ".local/state",
                 "XDG_CONFIG_HOME": home / ".config", "RATIFACT_BASE": home / "Projects"}.items():
        monkeypatch.setenv(k, str(v))
    for k in ("RATIFACT_CONFIG", "RATIFACT_LOG", "MEMORIA_PROYECTOS_CONFIG", "MEMORIA_PROYECTOS_LOG",
              "MEMORIA_PROYECTOS_BASE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("sys.platform", "linux")
    (home / "Projects").mkdir()
    return home


@pytest.fixture
def paquete(tmp_path):
    dest = tmp_path / "site-packages" / "ratifact"
    shutil.copytree(RAIZ_REPO / "ratifact" / "skills", dest / "skills")
    return dest


class ClaudeFalsoEnv:
    """Faithful stub of Claude Code 2.1.358 `claude mcp remove/add --scope user`."""

    def __init__(self, ruta: Path, fallar_add: str | None = None):
        self.ruta, self.fallar_add, self.llamadas = ruta, fallar_add, []

    def __call__(self, args, **kwargs):
        self.llamadas.append(args[1:])
        datos = json.loads(self.ruta.read_text(encoding="utf-8")) if self.ruta.exists() else {}
        servidores = datos.setdefault("mcpServers", {})
        if args[1:3] == ["mcp", "remove"]:
            servidores.pop(args[3], None)
            self.ruta.write_text(json.dumps(datos, indent=2), encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[1:3] == ["mcp", "add"]:
            if self.fallar_add is not None:
                return subprocess.CompletedProcess(args, 1, "", f"{self.fallar_add}: {' '.join(args[3:])}")
            sep = args.index("--")
            cabeza, cmd_args = args[3:sep], args[sep + 1:]
            # Real Claude Code 2.1.358 rejects --env placed before the server name.
            env_dict, nombre, i = {}, None, 0
            while i < len(cabeza):
                if cabeza[i] == "--scope":
                    i += 2
                elif cabeza[i] in ("--env", "-e"):
                    if nombre is None:
                        return subprocess.CompletedProcess(args, 1, "", "error: missing server name before --env")
                    k, v = cabeza[i + 1].split("=", 1)
                    env_dict[k] = v
                    i += 2
                else:
                    nombre = cabeza[i]
                    i += 1
            servidores[nombre] = {"type": "stdio", "command": cmd_args[0], "args": cmd_args[1:], "env": env_dict}
            self.ruta.write_text(json.dumps(datos, indent=2), encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 1, "", "unknown command")


def _toml_str(v: str) -> str:
    return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")


def _ruta_modo(casa: Path, modo: str) -> Path:
    return {
        "claude-desktop": casa / ".config/Claude/claude_desktop_config.json",
        "claude-code-file": casa / ".claude.json", "claude-code-cli": casa / ".claude.json",
        "pi": casa / ".pi/agent/mcp.json", "codex": casa / ".codex/config.toml",
    }[modo]


def _escribir_cliente(casa: Path, modo: str, clave: str, cmd: str, env: dict[str, str] | None,
                      codex_inline: bool = False) -> Path:
    ruta = _ruta_modo(casa, modo)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if modo == "codex":
        lineas = ['model = "gpt-5"\n\n', f"[mcp_servers.{clave}]\n", f"command = {_toml_str(cmd)}\n",
                  'args = ["serve"]\n']
        if env is not None:
            if codex_inline:
                pares = ", ".join(f"{json.dumps(k)} = {_toml_str(v)}" for k, v in env.items())
                lineas.append(f"env = {{ {pares} }}\n")
            else:
                lineas.append(f"\n[mcp_servers.{clave}.env]\n")
                lineas += [f"{json.dumps(k)} = {_toml_str(v)}\n" for k, v in env.items()]
        ruta.write_text("".join(lineas), encoding="utf-8")
    else:
        ent: dict = {"command": cmd, "args": ["serve"]}
        if modo.startswith("claude-code"):
            ent = {"type": "stdio", **ent}
        if env is not None:
            ent["env"] = dict(env)
        ruta.write_text(json.dumps({"mcpServers": {clave: ent}}, indent=2) + "\n", encoding="utf-8")
    return ruta


def _leer_env_cliente(casa: Path, modo: str) -> dict[str, str] | None:
    ruta = _ruta_modo(casa, modo)
    if modo == "codex":
        datos = _toml.loads(ruta.read_text(encoding="utf-8"))
        ent = datos["mcp_servers"]["ratifact"]
    else:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        ent = datos["mcpServers"]["ratifact"]
    return ent.get("env")


def _cliente_de(modo: str):
    from ratifact import clientes
    nombre = "claude-code" if modo.startswith("claude-code") else modo
    cli = "/usr/bin/claude" if modo == "claude-code-cli" else None
    return next(c for c in clientes.clientes(claude=cli) if c.nombre == nombre)


def _doctor_clientes(paquete: Path, monkeypatch, claude=None):
    from ratifact import doctor
    monkeypatch.setattr("shutil.which", lambda *_a, **_k: claude)
    return doctor.informe(procesos=lambda: [], paquete=paquete, log_viejo=None)


# ───────────── Criteria 1 & 2: matrix of (a)-(f) × 4 clients (+ claude CLI) × right/old cmd ─────────────

@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("caso", ["a", "b", "c", "d", "e", "f"])
@pytest.mark.parametrize("cmd_ok", [True, False])
def test_matriz_env_todos_los_clientes(casa, paquete, monkeypatch, modo, caso, cmd_ok):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    from ratifact import clientes
    cfg = casa / "custom" / "projects.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{}\n", encoding="utf-8")
    iniciales = {
        "a": {"RATIFACT_CONFIG": str(cfg)}, "b": {"RATIFACT_CONFIG": str(cfg), "MY_VAR": "secret-val"},
        "c": {"MY_VAR": "secret-val"}, "d": {"MEMORIA_PROYECTOS_CONFIG": "/old/p.json", "MY_VAR": "secret-val"},
        "e": {"MEMORIA_PROYECTOS_CONFIG": "/old/p.json"}, "f": {},
    }[caso]
    esperado_env = {k: v for k, v in iniciales.items() if not k.startswith("MEMORIA_PROYECTOS_")}
    ruta = _escribir_cliente(casa, modo, "ratifact", EXE if cmd_ok else OLD_EXE, iniciales)
    bytes_antes = ruta.read_bytes()
    falso = ClaudeFalsoEnv(ruta) if modo == "claude-code-cli" else None
    c = _cliente_de(modo)
    plan = clientes.planificar(c, EXE)
    sin_cambio = cmd_ok and caso in ("a", "b", "c", "f")
    if sin_cambio:
        assert plan.estado == clientes.CONFIGURADO and not plan.cambia
        clientes.aplicar(plan, correr=falso)
        assert ruta.read_bytes() == bytes_antes
        assert not list(ruta.parent.glob(ruta.name + ".bak-ratifact-*"))
    else:
        assert plan.estado == clientes.VIEJA and plan.cambia
        clientes.aplicar(plan, correr=falso)
        got = _leer_env_cliente(casa, modo)
        if esperado_env:
            assert got == esperado_env
        elif modo == "claude-code-cli":
            assert got == {}
        else:
            assert got is None                                  # `env` omitted when empty
        bytes_despues = ruta.read_bytes()
        plan2 = clientes.planificar(_cliente_de(modo), EXE)
        assert plan2.estado == clientes.CONFIGURADO and not plan2.cambia
        assert ruta.read_bytes() == bytes_despues
    lineas, acciones = _doctor_clientes(paquete, monkeypatch, claude="/usr/bin/claude" if modo == "claude-code-cli" else None)
    texto = "\n".join(lineas)
    assert "secret-val" not in texto and "secret-val" not in "\n".join(acciones)
    if "RATIFACT_CONFIG" in esperado_env:
        assert f"RATIFACT_CONFIG={cfg}" in texto
    assert not [a for a in acciones if c.titulo in a]


# ───────────── Criterion 3: missing RATIFACT_CONFIG (with/without default; relative & ${...}) ─────────────

@pytest.mark.parametrize("modo", MODOS)
def test_ratifact_config_inexistente_con_y_sin_defecto(casa, paquete, monkeypatch, modo):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    from ratifact import clientes
    faltante = str(casa / "no-existe" / "projects.json")
    ruta = _escribir_cliente(casa, modo, "ratifact", EXE, {"RATIFACT_CONFIG": faltante, "KEEP": "ok"})
    # Without default config: install leaves it untouched; doctor warns without recommending install --apply.
    antes = ruta.read_bytes()
    plan = clientes.planificar(_cliente_de(modo), EXE)
    assert plan.estado == clientes.CONFIGURADO and not plan.cambia
    assert ruta.read_bytes() == antes
    lineas, acciones = _doctor_clientes(paquete, monkeypatch)
    assert f"RATIFACT_CONFIG={faltante} (does not exist)" in "\n".join(lineas)
    aviso = [a for a in acciones if _cliente_de(modo).titulo in a]
    assert len(aviso) == 1 and faltante in aviso[0]
    assert "ratifact install" not in aviso[0] and "ratifact upgrade" not in aviso[0]
    # Now create default config: doctor flags it recommending install --apply; install removes only RATIFACT_CONFIG.
    defecto = casa / ".config/ratifact/projects.json"
    defecto.parent.mkdir(parents=True, exist_ok=True)
    defecto.write_text("{}\n", encoding="utf-8")
    _, acciones2 = _doctor_clientes(paquete, monkeypatch)
    aviso2 = [a for a in acciones2 if _cliente_de(modo).titulo in a]
    assert any("RATIFACT_CONFIG" in a and "ratifact install --apply" in a for a in aviso2)
    falso = ClaudeFalsoEnv(ruta) if modo == "claude-code-cli" else None
    plan2 = clientes.planificar(_cliente_de(modo), EXE)
    assert plan2.estado == clientes.VIEJA and plan2.config_quitada and "RATIFACT_CONFIG" in plan2.descripcion
    resumen = clientes.aplicar(plan2, correr=falso)
    assert "RATIFACT_CONFIG" in resumen
    assert _leer_env_cliente(casa, modo) == {"KEEP": "ok"}
    assert clientes.planificar(_cliente_de(modo), EXE).estado == clientes.CONFIGURADO


@pytest.mark.parametrize("ruta_val", ["projects.json", "./sub/projects.json", "${HOME}/projects.json",
                                      "/tmp/${USER}/projects.json"])
def test_ratifact_config_relativa_o_con_variable_no_se_quita(casa, paquete, monkeypatch, ruta_val):
    from ratifact import clientes
    defecto = casa / ".config/ratifact/projects.json"
    defecto.parent.mkdir(parents=True)
    defecto.write_text("{}\n", encoding="utf-8")
    ruta = _escribir_cliente(casa, "claude-desktop", "ratifact", EXE, {"RATIFACT_CONFIG": ruta_val})
    antes = ruta.read_bytes()
    plan = clientes.planificar(_cliente_de("claude-desktop"), EXE)
    assert plan.estado == clientes.CONFIGURADO and not plan.cambia and ruta.read_bytes() == antes
    _, acciones = _doctor_clientes(paquete, monkeypatch)
    assert not [a for a in acciones if "Claude Desktop" in a]


# ───────────── Criterion 4: special values + Codex inline env + uneditable Codex manual step ─────────────

VALORES_ESPECIALES = {
    "SPACES": "hello world with  spaces", "QUOTES": 'say "hi" and \'bye\'', "EQUALS": "a=b=c",
    "HASH": "color #ff00aa # comment", "BACKSLASH": r"C:\path\to\dir\\", "NEWLINE": "line1\nline2",
    "EMPTY": "", "HOME_REF": "${HOME}/.config/custom",
}


@pytest.mark.parametrize("modo,inline", [
    ("claude-desktop", False), ("claude-code-cli", False), ("pi", False), ("codex", False), ("codex", True),
])
def test_valores_especiales_se_conservan_sin_alterar(casa, modo, inline):
    if modo == "codex" and _toml is None:
        pytest.skip("no TOML parser")
    from ratifact import clientes
    ruta = _escribir_cliente(casa, modo, "memoria-proyectos", OLD_EXE, VALORES_ESPECIALES, codex_inline=inline)
    falso = ClaudeFalsoEnv(ruta) if modo == "claude-code-cli" else None
    plan = clientes.planificar(_cliente_de(modo), EXE)
    assert plan.cambia
    clientes.aplicar(plan, correr=falso)
    assert _leer_env_cliente(casa, modo) == VALORES_ESPECIALES
    assert clientes.planificar(_cliente_de(modo), EXE).estado == clientes.CONFIGURADO


@pytest.mark.parametrize("texto", [
    '[mcp_servers]\nmemoria-proyectos = { command = "uv", env = { SECRET = "MARK_XYZ" } }\n',
    'mcp_servers.memoria-proyectos.command = "uv"\nmcp_servers.memoria-proyectos.env.SECRET = "MARK_XYZ"\n',
    '[mcp_servers.memoria-proyectos]\ncommand = """uv"""\n[mcp_servers.memoria-proyectos.env]\nSECRET = "MARK_XYZ"\n',
])
def test_codex_no_editable_rechaza_sin_tocar_ni_pedir_borrar_env(casa, texto):
    if _toml is None:
        pytest.skip("no TOML parser")
    from ratifact import clientes
    ruta = _ruta_modo(casa, "codex")
    ruta.parent.mkdir(parents=True)
    ruta.write_text(texto, encoding="utf-8")
    plan = clientes.planificar(_cliente_de("codex"), EXE)
    assert plan.estado.startswith("error") and "[mcp_servers.ratifact]" in plan.error
    assert "delete its `.env`" not in plan.error.lower() and "MARK_XYZ" not in plan.error
    assert ruta.read_text(encoding="utf-8") == texto


# ───────────── Criterion 5: real `claude` CLI in an isolated temporary HOME ─────────────

def test_claude_real_preserva_env_con_espacios(casa, monkeypatch):
    real_claude = shutil.which("claude")
    if not real_claude:
        pytest.skip("`claude` CLI not installed")
    for k in list(os.environ):
        if k.startswith("CLAUDE"):
            monkeypatch.delenv(k, raising=False)
    from ratifact import clientes
    cfg = casa / "dir with space" / "projects.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{}\n", encoding="utf-8")
    esperado = {"RATIFACT_CONFIG": str(cfg), "USER_NOTE": "two words here"}
    _escribir_cliente(casa, "claude-code-cli", "memoria-proyectos", OLD_EXE, esperado)
    c = next(x for x in clientes.clientes(claude=real_claude) if x.nombre == "claude-code")
    plan = clientes.planificar(c, EXE)
    assert plan.cambia
    clientes.aplicar(plan)                                      # runs real subprocess.run with real claude
    assert _leer_env_cliente(casa, "claude-code-cli") == esperado
    assert clientes.planificar(c, EXE).estado == clientes.CONFIGURADO


# ───────────── Criterion 6: rollback when `claude mcp add` fails after `mcp remove` ─────────────

def test_claude_cli_fallo_tras_remove_restaura_archivo(casa):
    from ratifact import clientes
    ruta = _escribir_cliente(casa, "claude-code-cli", "memoria-proyectos", OLD_EXE,
                             {"MY_TOKEN": "SUPER_SECRET_777"})
    os.chmod(ruta, 0o600)
    antes = ruta.read_bytes()
    falso = ClaudeFalsoEnv(ruta, fallar_add="Invalid environment variable format")
    plan = clientes.planificar(_cliente_de("claude-code-cli"), EXE)
    with pytest.raises(clientes.ErrorInstalacion) as exc:
        clientes.aplicar(plan, correr=falso)
    msg = str(exc.value)
    assert "restored" in msg and "SUPER_SECRET_777" not in msg and "MY_TOKEN" in msg
    assert ruta.read_bytes() == antes and stat.S_IMODE(ruta.stat().st_mode) == 0o600
    assert not list(ruta.parent.glob(ruta.name + ".bak-ratifact-*"))


# ───────────── Criterion 7: secret never in stdout/stderr + backup permissions ─────────────

def test_secretos_nunca_en_salida_y_permisos_de_respaldo(casa, paquete, capsys, monkeypatch):
    from ratifact import archivos, clientes, doctor, instalar
    marca = "SECRET_MARKER_9F2A"
    cfg = casa / "cfg" / "projects.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{}\n", encoding="utf-8")
    for modo in ("claude-desktop", "claude-code-cli", "pi", "codex"):
        if modo == "codex" and _toml is None:
            continue
        r = _escribir_cliente(casa, modo, "memoria-proyectos", OLD_EXE,
                              {"RATIFACT_CONFIG": str(cfg), "API_SECRET": marca})
        os.chmod(r, 0o644)
    falso = ClaudeFalsoEnv(_ruta_modo(casa, "claude-code-cli"))
    # Plan, apply, doctor: marker must never appear in stdout or stderr.
    instalar.main(aplicar=False, ejecutable=EXE, paquete=paquete, claude="/usr/bin/claude", procesos=lambda: [])
    io_plan = capsys.readouterr()
    assert marca not in io_plan.out and marca not in io_plan.err
    assert sin_citas(io_plan.out) == [] and sin_espanol(io_plan.out) == []
    instalar.main(aplicar=True, ejecutable=EXE, paquete=paquete, claude="/usr/bin/claude",
                  correr=falso, procesos=lambda: [])
    io_apply = capsys.readouterr()
    assert marca not in io_apply.out and marca not in io_apply.err
    assert sin_citas(io_apply.out) == [] and sin_espanol(io_apply.out) == []
    monkeypatch.setattr("shutil.which", lambda *_a, **_k: "/usr/bin/claude")
    doctor.main(procesos=lambda: [], paquete=paquete, log_viejo=None)
    io_doc = capsys.readouterr()
    assert marca not in io_doc.out and marca not in io_doc.err
    assert "API_SECRET" in io_doc.out and f"RATIFACT_CONFIG={cfg}" in io_doc.out
    # Backups contain the file content and are never more open than original (0o600 for 0o644/0o600, 0o400 for 0o400).
    for modo, orig_mode, max_mode in (("claude-desktop", 0o644, 0o600), ("pi", 0o600, 0o600), ("codex", 0o400, 0o400)):
        if modo == "codex" and _toml is None:
            continue
        p = casa / f"perm-{modo}.json"
        p.write_text(json.dumps({"secret": marca}), encoding="utf-8")
        os.chmod(p, orig_mode)
        bak = archivos.respaldar(p)
        assert bak is not None and marca in bak.read_text(encoding="utf-8")
        bak_mode = stat.S_IMODE(bak.stat().st_mode)
        assert bak_mode == max_mode and (bak_mode & ~orig_mode) == 0
    # Invalid JSON/TOML/env must also never leak the secret.
    bad_json = _ruta_modo(casa, "claude-desktop")
    for raw in (f'{{"mcpServers": {{"ratifact": {{"env": "{marca}"}}}}}}',
                f'{{"mcpServers": {{"ratifact": {{"env": {{"API_SECRET": "{marca}"}} broken}}}}}}'):
        bad_json.write_text(raw, encoding="utf-8")
        plan_bad = clientes.planificar(_cliente_de("claude-desktop"), EXE)
        assert plan_bad.error and marca not in plan_bad.error
    if _toml is not None:
        bad_toml = _ruta_modo(casa, "codex")
        for raw in (f'[mcp_servers.ratifact.env]\nAPI_SECRET = "{marca}" broken\n',
                    f'[mcp_servers.ratifact.env]\nAPI_SECRET = {marca}\n'):
            bad_toml.write_text(raw, encoding="utf-8")
            plan_bad = clientes.planificar(_cliente_de("codex"), EXE)
            assert plan_bad.error and marca not in plan_bad.error


# ───────────── Criterion 8: literal walkthroughs (i), (ii), (iii) in temporary HOME ─────────────

def _listar_proyectos_con_entrada(casa: Path, modo: str) -> str:
    env_cli = _leer_env_cliente(casa, modo) or {}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RATIFACT_", "MEMORIA_PROYECTOS_"))}
    env.update({"HOME": str(casa), "XDG_CONFIG_HOME": str(casa / ".config"),
                "XDG_STATE_HOME": str(casa / ".local/state"), "RATIFACT_BASE": str(casa / "Projects"), **env_cli})
    code = f"import sys; sys.path.insert(0, {str(RAIZ_REPO)!r}); from ratifact.herramientas.contexto_documentos import list_projects; print(list_projects())"
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return r.stdout


def test_recorrido_i_y_ii_variable_en_terminal_y_clientes(casa, paquete, capsys, monkeypatch):
    from ratifact import doctor, instalar
    cfg = casa / "externa" / "projects.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("RATIFACT_CONFIG", str(cfg))
    srv = recargar_servidor()
    assert not srv.register_project(name="demo", path=str(crear_repo(casa / "Projects/demo"))).startswith("ERROR")
    # (ii) Variable ONLY in terminal: install configures clients without copying it, and prints per-client steps.
    for d in (".config/Claude", ".pi/agent", ".codex"):
        (casa / d).mkdir(parents=True, exist_ok=True)
    (casa / ".claude.json").write_text("{}\n", encoding="utf-8")
    falso = ClaudeFalsoEnv(casa / ".claude.json")
    rc = instalar.main(aplicar=True, ejecutable=EXE, paquete=paquete, claude="/usr/bin/claude",
                       correr=falso, procesos=lambda: [])
    out = capsys.readouterr().out
    assert rc == 0 and sin_citas(out) == [] and sin_espanol(out) == []
    for modo in ("claude-desktop", "claude-code-cli", "pi", "codex"):
        if modo == "codex" and _toml is None:
            continue
        assert "RATIFACT_CONFIG" not in (_leer_env_cliente(casa, modo) or {})
    # Follow the printed warnings literally for every client.
    for modo in ("claude-desktop", "pi"):
        assert f'add `"env": {{"RATIFACT_CONFIG": {json.dumps(str(cfg))}}}`' in out
        ruta = _ruta_modo(casa, modo)
        d = json.loads(ruta.read_text(encoding="utf-8"))
        d["mcpServers"]["ratifact"]["env"] = {"RATIFACT_CONFIG": str(cfg)}
        ruta.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    assert "claude mcp remove" not in out
    m_cc = re.search(r'Claude Code:.*?add `("RATIFACT_CONFIG": [^`]+)` to `"env"` inside `mcpServers\.ratifact`', out)
    assert m_cc is not None, out
    ruta_cc = _ruta_modo(casa, "claude-code-cli")
    d_cc = json.loads(ruta_cc.read_text(encoding="utf-8"))
    assert d_cc["mcpServers"]["ratifact"]["env"] == {}
    d_cc["mcpServers"]["ratifact"]["env"].update(json.loads("{" + m_cc.group(1) + "}"))
    ruta_cc.write_text(json.dumps(d_cc, indent=2) + "\n", encoding="utf-8")
    if _toml is not None:
        m_toml = re.search(r"Codex:.*?add `(\[mcp_servers\.ratifact\.env\])` with `(RATIFACT_CONFIG = [^`]+)`", out)
        assert m_toml is not None, out
        with open(_ruta_modo(casa, "codex"), "a", encoding="utf-8") as f:
            f.write(f"\n{m_toml.group(1)}\n{m_toml.group(2)}\n")
    # (i) Now RATIFACT_CONFIG is in terminal AND every client: install --apply and doctor have no client actions.
    rc2 = instalar.main(aplicar=True, ejecutable=EXE, paquete=paquete, claude="/usr/bin/claude",
                        correr=falso, procesos=lambda: [])
    out2 = capsys.readouterr().out
    assert rc2 == 0 and "Nothing to do: everything is already installed." in out2
    assert "not in " not in out2
    _, acciones = _doctor_clientes(paquete, monkeypatch, claude="/usr/bin/claude")
    assert not [a for a in acciones if any(n in a for n in ("Claude Desktop", "Claude Code", "Pi", "Codex"))]
    for modo in ("claude-desktop", "claude-code-cli", "pi", "codex"):
        if modo == "codex" and _toml is None:
            continue
        assert "- demo:" in _listar_proyectos_con_entrada(casa, modo)


def test_recorrido_iii_upgrade_luego_install_limpia_variable(casa, paquete, capsys, monkeypatch):
    from ratifact import instalar, upgrade
    cfg = casa / "vieja" / "projects.json"
    cfg.parent.mkdir(parents=True)
    repo = crear_repo(casa / "Projects/demo")
    mem = casa / "Projects/.ratifact/demo"
    cfg.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("RATIFACT_CONFIG", str(cfg))
    srv = recargar_servidor()
    assert not srv.register_project(name="demo", path=str(repo)).startswith("ERROR")
    datos = json.loads(cfg.read_text(encoding="utf-8"))
    cfg.write_text(json.dumps({"demo": {"ruta": datos["demo"]["path"], "memoria": str(mem)}}, indent=2) + "\n")
    for modo in ("claude-desktop", "claude-code-cli", "pi", "codex"):
        if modo == "codex" and _toml is None:
            continue
        _escribir_cliente(casa, modo, "ratifact", EXE, {"RATIFACT_CONFIG": str(cfg), "KEEP": "1"})
    assert upgrade.main(aplicar=True, procesos=lambda: [], log_viejo=casa / "sin-log", origen=casa / "sin-src") == 0
    capsys.readouterr()
    assert not cfg.exists() and (casa / ".config/ratifact/projects.json").is_file()
    monkeypatch.delenv("RATIFACT_CONFIG")
    falso = ClaudeFalsoEnv(casa / ".claude.json")
    rc = instalar.main(aplicar=True, ejecutable=EXE, paquete=paquete, claude="/usr/bin/claude",
                       correr=falso, procesos=lambda: [])
    out = capsys.readouterr().out
    assert rc == 0 and "RATIFACT_CONFIG" in out
    _, acciones = _doctor_clientes(paquete, monkeypatch, claude="/usr/bin/claude")
    assert not [a for a in acciones if any(n in a for n in ("Claude Desktop", "Claude Code", "Pi", "Codex"))]
    for modo in ("claude-desktop", "claude-code-cli", "pi", "codex"):
        if modo == "codex" and _toml is None:
            continue
        assert _leer_env_cliente(casa, modo) == {"KEEP": "1"}
        assert "- demo:" in _listar_proyectos_con_entrada(casa, modo)
