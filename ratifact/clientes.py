"""MCP clients that `ratifact install` configures and `ratifact doctor` reports: Claude Desktop, Claude Code
(`claude mcp add --scope user` if the `claude` executable exists, otherwise ~/.claude.json), Pi and Codex. Each ends
with the server key `ratifact`, the absolute path of the installed executable, and args ["serve"]; existing user
environment variables are preserved (dropping only ignored MEMORIA_PROYECTOS_* and stale RATIFACT_CONFIG when the
default config exists), while new entries are created without `env`. Planning only reads; `aplicar` writes through
ratifact.archivos (validation, backup, atomic replace)."""
from __future__ import annotations

import json
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ratifact import clientes_env as ce
from ratifact import clientes_toml
from ratifact.archivos import ErrorInstalacion, escribir_validado, leer_json, respaldar, restaurar, texto_json

CLAVE, CLAVE_VIEJA = clientes_toml.CLAVE, clientes_toml.CLAVE_VIEJA
CONFIGURADO, VIEJA = "configured with ratifact", "old configuration"
SIN_CONFIGURAR, NO_ENCONTRADO = "not configured", "not found"
NOMBRES = {"claude-desktop": "Claude Desktop", "claude-code": "Claude Code", "pi": "Pi", "codex": "Codex"}
_BUSCAR = object()

__all__ = ["ErrorInstalacion", "clientes", "planificar", "aplicar"]


@dataclass
class Cliente:
    nombre: str
    archivo: Path
    encontrado: bool
    formato: str = "json"                   # json | toml
    cli: str | None = None                  # Claude Code: the `claude` executable, if it exists

    @property
    def titulo(self) -> str:
        return NOMBRES[self.nombre]


def _carpeta_desktop(home: Path) -> Path:
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude"
    return home / ".config" / "Claude"


def clientes(claude=_BUSCAR) -> list[Cliente]:
    """The four clients, with whether they are installed on this machine (read at every call, from HOME)."""
    home = Path.home()
    claude = shutil.which("claude") if claude is _BUSCAR else claude
    desktop = _carpeta_desktop(home)
    return [
        Cliente("claude-desktop", desktop / "claude_desktop_config.json", desktop.is_dir()),
        Cliente("claude-code", home / ".claude.json",
                bool(claude) or (home / ".claude.json").exists() or (home / ".claude").is_dir(), cli=claude),
        Cliente("pi", home / ".pi" / "agent" / "mcp.json", (home / ".pi" / "agent").is_dir()),
        Cliente("codex", home / ".codex" / "config.toml", (home / ".codex").is_dir(), formato="toml"),
    ]


@dataclass
class EstadoCliente:
    estado: str
    env: dict[str, str] = field(default_factory=dict)
    config_estado: str = "ausente"
    ignoradas: list[str] = field(default_factory=list)
    clave_o_comando_viejo: bool = False


@dataclass
class PlanCliente:
    cliente: Cliente
    estado: str
    error: str = ""
    texto: str | None = None                # new content of the file (edit by file)
    comandos: list[list[str]] = field(default_factory=list)      # `claude …` calls (edit by CLI)
    descripcion: str = ""
    ejecutable: str = ""
    env_actual: dict[str, str] = field(default_factory=dict)
    env_final: dict[str, str] = field(default_factory=dict)
    config_quitada: bool = False
    ignoradas_quitadas: list[str] = field(default_factory=list)

    @property
    def cambia(self) -> bool:
        return self.texto is not None or bool(self.comandos)


def _entrada_actual(servidores):
    if not isinstance(servidores, dict):
        return None
    return servidores[CLAVE] if CLAVE in servidores else servidores.get(CLAVE_VIEJA)


def estado_servidores(servidores, exe: str | None) -> str:
    if not isinstance(servidores, dict):
        return SIN_CONFIGURAR
    if CLAVE_VIEJA in servidores:
        return VIEJA
    e = servidores.get(CLAVE)
    if e is None:
        return SIN_CONFIGURAR
    if not isinstance(e, dict):
        return VIEJA
    _, ignoradas, quitar_cfg = ce.filtrar_env(ce.leer_env(e, CLAVE))
    cmd_ok = e.get("command") == exe if exe else Path(str(e.get("command"))).name == "ratifact"
    ok = e.get("args") == ["serve"] and cmd_ok and not ignoradas and not quitar_cfg
    return CONFIGURADO if ok else VIEJA


def _servidores(c: Cliente, datos: dict):
    return datos.get("mcp_servers" if c.formato == "toml" else "mcpServers")


def leer(c: Cliente) -> tuple[dict, str]:
    """(parsed data, original text). ErrorInstalacion if the file cannot be parsed."""
    if c.formato == "toml":
        texto = c.archivo.read_text(encoding="utf-8") if c.archivo.exists() else ""
        return clientes_toml.parsear(texto, str(c.archivo)), texto
    return leer_json(c.archivo), c.archivo.read_text(encoding="utf-8") if c.archivo.exists() else ""


def inspeccionar(c: Cliente, exe: str | None = None) -> EstadoCliente:
    """Read-only inspection of one client's server entry and env (for doctor and post-CLI verification)."""
    if not c.encontrado:
        return EstadoCliente(NO_ENCONTRADO)
    try:
        datos, _ = leer(c)
        servidores = _servidores(c, datos)
        if not isinstance(servidores, dict):
            return EstadoCliente(SIN_CONFIGURAR)
        ent = _entrada_actual(servidores)
        if ent is None:
            vieja = CLAVE_VIEJA in servidores
            return EstadoCliente(VIEJA if vieja else SIN_CONFIGURAR, clave_o_comando_viejo=vieja)
        if not isinstance(ent, dict):
            return EstadoCliente(VIEJA, clave_o_comando_viejo=True)
        env = ce.leer_env(ent, str(c.archivo))
        _, ignoradas, quitar_cfg = ce.filtrar_env(env)
        cfg_est = ce.estado_config_cliente(env)
        cmd_ok = ent.get("command") == exe if exe else Path(str(ent.get("command"))).name == "ratifact"
        clave_o_cmd = (CLAVE_VIEJA in servidores) or not (ent.get("args") == ["serve"] and cmd_ok)
        est = VIEJA if (clave_o_cmd or ignoradas or quitar_cfg) else CONFIGURADO
        return EstadoCliente(est, env=env, config_estado=cfg_est, ignoradas=ignoradas,
                             clave_o_comando_viejo=clave_o_cmd)
    except ErrorInstalacion as e:
        return EstadoCliente(f"error: {e}")


def estado(c: Cliente, exe: str | None = None) -> str:
    """configured with ratifact / old configuration / not configured / not found / error: … (doctor)."""
    return inspeccionar(c, exe).estado


def _entrada_json(c: Cliente, servidores: dict, exe: str, env_final: dict[str, str]) -> dict:
    fuente = servidores.get(CLAVE) if CLAVE in servidores else servidores.get(CLAVE_VIEJA) or {}
    extra = {k: v for k, v in (fuente if isinstance(fuente, dict) else {}).items()
             if k not in ("type", "command", "args", "env")}
    entrada = {**({"type": "stdio"} if c.nombre == "claude-code" else {}), "command": exe, "args": ["serve"], **extra}
    if env_final:
        entrada["env"] = dict(env_final)
    return entrada


def _reemplazar_json(c: Cliente, datos: dict, exe: str, env_final: dict[str, str]) -> dict:
    """Same data with `ratifact` where the first of ratifact / memoria-proyectos was (or at the end)."""
    servidores = datos.get("mcpServers") or {}
    entrada, nuevos = _entrada_json(c, servidores, exe, env_final), {}
    for k, v in servidores.items():
        if k in (CLAVE, CLAVE_VIEJA):
            nuevos.setdefault(CLAVE, entrada)
        else:
            nuevos[k] = v
    nuevos.setdefault(CLAVE, entrada)
    salida = dict(datos)
    salida["mcpServers"] = nuevos
    return salida


def _descripcion(estado_actual: str, servidores, ignoradas: list[str], quitar_cfg: bool) -> str:
    if estado_actual == SIN_CONFIGURAR:
        return f"add `{CLAVE}`"
    base = (f"replace `{CLAVE_VIEJA}` with `{CLAVE}`"
            if isinstance(servidores, dict) and CLAVE_VIEJA in servidores else f"update `{CLAVE}`")
    detalles: list[str] = []
    if quitar_cfg:
        detalles.append(f"remove missing {ce.CLAVE_CONFIG} (default configuration exists)")
    if ignoradas:
        detalles.append(f"remove ignored {', '.join(ignoradas)}")
    if detalles:
        return f"{base} ({'; '.join(detalles)})"
    return base if base.startswith("replace") else f'{base} (command, args ["serve"])'


def planificar(c: Cliente, exe: str) -> PlanCliente:
    """What `aplicar` would do for this client. Never writes."""
    if not c.encontrado:
        return PlanCliente(c, NO_ENCONTRADO, ejecutable=exe)
    try:
        datos, texto = leer(c)
        servidores = _servidores(c, datos)
        if servidores is not None and not isinstance(servidores, dict):
            raise ErrorInstalacion(f"{c.archivo}: the servers entry is not a table/object; nothing was changed.")
        ent = _entrada_actual(servidores)
        env_actual = ce.leer_env(ent, str(c.archivo)) if isinstance(ent, dict) else {}
        env_final, ignoradas, quitar_cfg = ce.filtrar_env(env_actual)
        actual = estado_servidores(servidores, exe)
        if actual == CONFIGURADO:
            return PlanCliente(c, actual, ejecutable=exe, env_actual=env_actual, env_final=env_actual)
        plan = PlanCliente(c, actual, descripcion=_descripcion(actual, servidores, ignoradas, quitar_cfg),
                           ejecutable=exe, env_actual=env_actual, env_final=env_final,
                           config_quitada=quitar_cfg, ignoradas_quitadas=ignoradas)
        if c.formato == "toml":
            plan.texto = clientes_toml.editar(texto, exe, env_final)
        elif c.cli:
            servidores = servidores or {}
            plan.comandos = [["mcp", "remove", k, "--scope", "user"] for k in (CLAVE_VIEJA, CLAVE) if k in servidores]
            agregar = ["mcp", "add", "--scope", "user", CLAVE]
            for k, v in env_final.items():
                agregar += ["--env", f"{k}={v}"]
            agregar += ["--", exe, "serve"]
            plan.comandos.append(agregar)
            plan.descripcion += " via `claude mcp add --scope user`"
        else:
            plan.texto = texto_json(_reemplazar_json(c, datos, exe, env_final))
        return plan
    except ErrorInstalacion as e:
        return PlanCliente(c, f"error: {e}", error=str(e), ejecutable=exe)
    except OSError as e:
        return PlanCliente(c, f"error: {e}", error=f"cannot read {c.archivo}: {e}", ejecutable=exe)


def _validador(c: Cliente, exe: str, env_final: dict[str, str]) -> Callable[[str], None]:
    def validar(texto: str) -> None:
        if c.formato == "toml":
            datos = clientes_toml.parsear(texto, f"the new {c.archivo.name}")
        else:
            try:
                datos = json.loads(texto)
            except ValueError as e:
                raise ErrorInstalacion(f"the new {c.archivo.name} does not parse ({e}); nothing was changed.")
        servidores = _servidores(c, datos)
        ent = _entrada_actual(servidores)
        env_nuevo = ce.leer_env(ent, f"the new {c.archivo.name}") if isinstance(ent, dict) else {}
        if estado_servidores(servidores, exe) != CONFIGURADO or env_nuevo != env_final:
            raise ErrorInstalacion(f"the new {c.archivo.name} does not have the expected `{CLAVE}` entry; "
                                   "nothing was changed.")
    return validar


def _aplicar_cli(plan: PlanCliente, correr: Callable) -> str:
    c = plan.cliente
    modo_orig = stat.S_IMODE(c.archivo.stat().st_mode) if c.archivo.exists() else None
    bak = respaldar(c.archivo)
    env_oculto = {**plan.env_actual, **plan.env_final}

    def revertir(motivo: str) -> None:
        if bak is not None:
            try:
                restaurar(c.archivo, bak, modo_orig)
                bak.unlink(missing_ok=True)
            except OSError as e:
                raise ErrorInstalacion(f"{motivo} (could not restore {c.archivo}: {e}; backup: {bak})") from None
            raise ErrorInstalacion(f"{motivo}; {c.archivo} was restored to its previous state") from None
        raise ErrorInstalacion(motivo) from None

    for args in plan.comandos:
        try:
            r = correr([c.cli, *args], capture_output=True, text=True)
        except OSError as e:
            revertir(f"`claude {ce.censurar_args(args)}` failed: {e}")
        if r.returncode != 0:
            detalle = ce.censurar_salida((r.stderr or r.stdout).strip(), env_oculto)[:300]
            revertir(f"`claude {ce.censurar_args(args)}` failed: {detalle}")
    info = inspeccionar(c, plan.ejecutable)
    if info.estado != CONFIGURADO or info.env != plan.env_final:
        revertir(f"after `claude mcp add`, {c.archivo} is in state '{info.estado}'")
    return f"{c.titulo}: {plan.descripcion}" + (f" (backup: {bak})" if bak else "")


def aplicar(plan: PlanCliente, correr: Callable = subprocess.run) -> str:
    """Executes the plan of one client; returns the summary line. ErrorInstalacion if it cannot."""
    c = plan.cliente
    if plan.error:
        raise ErrorInstalacion(plan.error)
    if not plan.cambia:
        return f"{c.titulo}: {plan.estado}"
    if plan.texto is not None:
        bak = escribir_validado(c.archivo, plan.texto, _validador(c, plan.ejecutable, plan.env_final))
        return f"{c.titulo}: {plan.descripcion} in {c.archivo}" + (f" (backup: {bak})" if bak else "")
    return _aplicar_cli(plan, correr)
