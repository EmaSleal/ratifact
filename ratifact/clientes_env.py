"""Environment-variable rules for MCP client entries: preserve user variables, remove ignored
MEMORIA_PROYECTOS_* variables, handle missing RATIFACT_CONFIG (remove when default exists, leave untouched
otherwise), summarize client env without ever revealing values of other variables, redact secrets from
CLI failures, and generate per-client instructions when terminal RATIFACT_CONFIG is missing in a client."""
from __future__ import annotations

import json
import shlex
from pathlib import Path

from ratifact import rutas
from ratifact.archivos import ErrorInstalacion

PREFIJO_IGNORADO = "MEMORIA_PROYECTOS_"
CLAVE_CONFIG = "RATIFACT_CONFIG"


def leer_env(entrada: dict, origen: str) -> dict[str, str]:
    """Validates and returns `entrada['env']` as a dict of str -> str. Never prints values in errors."""
    raw = entrada.get("env")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ErrorInstalacion(f"{origen}: `env` is not a table/object; nothing was changed.")
    salida: dict[str, str] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            nombre = k if isinstance(k, str) else "<non-string key>"
            raise ErrorInstalacion(f"{origen}: environment variable `{nombre}` must be a string; nothing was changed.")
        salida[k] = v
    return salida


def es_ruta_verificable(valor: str) -> bool:
    """True only for non-empty absolute paths (including ~) without `${...}` expansions."""
    if not valor or "${" in valor:
        return False
    return Path(valor).expanduser().is_absolute()


def estado_config_cliente(env: dict[str, str], defecto_existe: bool | None = None) -> str:
    """ausente | sin_verificar | existe | quitar (missing + default exists) | falta (missing + no default)."""
    if CLAVE_CONFIG not in env:
        return "ausente"
    valor = env[CLAVE_CONFIG]
    if not es_ruta_verificable(valor):
        return "sin_verificar"
    if Path(valor).expanduser().is_file():
        return "existe"
    hay_defecto = rutas.config_nueva().is_file() if defecto_existe is None else defecto_existe
    return "quitar" if hay_defecto else "falta"


def filtrar_env(env: dict[str, str], defecto_existe: bool | None = None) -> tuple[dict[str, str], list[str], bool]:
    """(kept_env, removed_ignored_names, removed_stale_config)."""
    ignoradas = [k for k in env if k.startswith(PREFIJO_IGNORADO)]
    quitar_cfg = estado_config_cliente(env, defecto_existe) == "quitar"
    nuevo = {k: v for k, v in env.items()
             if not k.startswith(PREFIJO_IGNORADO) and not (quitar_cfg and k == CLAVE_CONFIG)}
    return nuevo, ignoradas, quitar_cfg


def resumen_env(env: dict[str, str], defecto_existe: bool | None = None) -> str:
    """One-line display summary: shows RATIFACT_CONFIG path when set, and only names for all other variables."""
    if not env:
        return ""
    partes: list[str] = []
    if CLAVE_CONFIG in env:
        val = env[CLAVE_CONFIG]
        est = estado_config_cliente(env, defecto_existe)
        etiqueta = f"{CLAVE_CONFIG}={val}" if val else f'{CLAVE_CONFIG}=""'
        if est in ("quitar", "falta"):
            etiqueta += " (does not exist)"
        partes.append(etiqueta)
    for k in env:
        if k != CLAVE_CONFIG:
            partes.append(k)
    return "env: " + ", ".join(partes)


def censurar_args(args: list[str]) -> str:
    """Formats `claude` CLI args redacting values of all --env/-e variables except RATIFACT_CONFIG."""
    seguros: list[str] = []
    ocultar = False
    for a in args:
        if ocultar:
            if "=" in a:
                k, _ = a.split("=", 1)
                seguros.append(a if k == CLAVE_CONFIG else f"{k}=<redacted>")
            else:
                seguros.append("<redacted>")
            ocultar = False
        else:
            seguros.append(a)
            ocultar = a in ("--env", "-e")
    return " ".join(seguros)


def censurar_salida(texto: str, env: dict[str, str]) -> str:
    """Replaces any non-empty value of non-RATIFACT_CONFIG env variables in CLI output before displaying."""
    secretos: set[str] = set()
    for k, v in env.items():
        if k != CLAVE_CONFIG and v:
            secretos.update((v, json.dumps(v)[1:-1], shlex.quote(v)))
    for s in sorted((x for x in secretos if x), key=len, reverse=True):
        texto = texto.replace(s, "<redacted>")
    return texto


def _toml_str(valor: str) -> str:
    return json.dumps(valor, ensure_ascii=False).replace("\x7f", "\\u007f")


def forma_env_json(texto: str) -> str:
    """ausente | objeto for `mcpServers.ratifact.env` in a JSON client file."""
    if not texto.strip():
        return "ausente"
    try:
        datos = json.loads(texto)
    except ValueError:
        return "ausente"
    servidores = datos.get("mcpServers") if isinstance(datos, dict) else None
    ent = servidores.get("ratifact") if isinstance(servidores, dict) else None
    return "objeto" if isinstance(ent, dict) and isinstance(ent.get("env"), dict) else "ausente"


def forma_env_archivo(cliente, texto: str | None = None) -> str:
    """Inspects the current or planned text of a client file to see how `ratifact`'s `env` is laid out."""
    if texto is None:
        if not cliente.archivo.is_file():
            return "ausente"
        try:
            texto = cliente.archivo.read_text(encoding="utf-8")
        except OSError:
            return "ausente"
    if cliente.formato == "toml":
        from ratifact import clientes_toml
        try:
            return clientes_toml.forma_env(texto)
        except ErrorInstalacion:
            return "ausente"
    return forma_env_json(texto)


def _forma_plan(plan_cliente) -> str:
    if plan_cliente.texto is not None:
        return forma_env_archivo(plan_cliente.cliente, plan_cliente.texto)
    if plan_cliente.cliente.cli:
        return "objeto"                                 # `claude mcp add` always writes `"env": {...}` (even `{}`)
    return "objeto" if plan_cliente.env_final else "ausente"


def aviso_variable_terminal(cliente, env_final: dict[str, str], valor_terminal: str,
                            forma_env: str | None = None, primero_aplicar: bool = False) -> str | None:
    """Warning + literal per-client instruction when terminal RATIFACT_CONFIG is missing in a found client."""
    if not valor_terminal or CLAVE_CONFIG in env_final:
        return None
    forma = forma_env if forma_env is not None else (
        ("tabla" if cliente.formato == "toml" else "objeto") if env_final else "ausente"
    )
    prefijo = (f"{cliente.titulo}: {CLAVE_CONFIG} is set in your terminal but not in {cliente.archivo} "
               "(install does not copy it). ")
    inicio = "To use it there, first run `ratifact install --apply`, then " if primero_aplicar else "To use it there, "
    if cliente.formato == "toml":
        linea = f"{CLAVE_CONFIG} = {_toml_str(valor_terminal)}"
        if forma == "tabla":
            paso = f"add `{linea}` under `[mcp_servers.ratifact.env]` in {cliente.archivo}."
        elif forma == "inline":
            paso = f"add `{linea}` to `env = {{ ... }}` inside `[mcp_servers.ratifact]` in {cliente.archivo}."
        elif forma == "punteada":
            paso = f"add `env.{linea}` under `[mcp_servers.ratifact]` in {cliente.archivo}."
        else:
            paso = f"add `[mcp_servers.ratifact.env]` with `{linea}` to {cliente.archivo}."
        return prefijo + inicio + paso
    par = f'"{CLAVE_CONFIG}": {json.dumps(valor_terminal, ensure_ascii=False)}'
    if forma != "ausente":
        paso = f'add `{par}` to `"env"` inside `mcpServers.ratifact` in {cliente.archivo}.'
    else:
        paso = f'add `"env": {{{par}}}` inside `mcpServers.ratifact` in {cliente.archivo}.'
    return prefijo + inicio + paso


def avisos_variable_terminal(planes: list, valor_terminal: str, aplicado: bool = False) -> list[str]:
    """Per-client warnings when terminal RATIFACT_CONFIG is missing in found clients."""
    if not valor_terminal:
        return []
    from ratifact import clientes as cl
    salida: list[str] = []
    for p in planes:
        if not p.cliente.encontrado or p.error:
            continue
        if aplicado:
            info = cl.inspeccionar(p.cliente, p.ejecutable)
            if info.estado == cl.CONFIGURADO:
                env_ref, forma, primero = info.env, forma_env_archivo(p.cliente), False
            else:
                env_ref, forma, primero = p.env_final, _forma_plan(p), p.cambia
        elif not p.cambia:
            env_ref, forma, primero = p.env_final, forma_env_archivo(p.cliente), False
        else:
            env_ref, forma, primero = p.env_final, _forma_plan(p), True
        aviso = aviso_variable_terminal(p.cliente, env_ref, valor_terminal, forma, primero_aplicar=primero)
        if aviso:
            salida.append(aviso)
    return salida
