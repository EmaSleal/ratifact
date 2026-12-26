"""Doctor, projects section: shows `main_branch` / `size_baseline` / `premortem` and checks (read-only, git plumbing
only) that the baseline file exists on the main branch. Informs only: never adds a pending action and never raises."""
from __future__ import annotations

from pathlib import Path

from ratifact.config import ErrorMemoria, _es_repo
from ratifact.linea_base import (CLAVE_BASE, CLAVE_RAMA, _git, _leer_blob, opcion_repo, rama_principal,
                                 validar_ruta_base)
from ratifact.proyectos_aux import CLAVE_PREMORTEM


def _ambitos(entrada: dict) -> list[str]:
    """'' = valor del proyecto (texto); si no, un repositorio. Los repositorios son los de los diccionarios por repo."""
    ambitos: set[str] = set()
    dicts = [entrada[c] for c in (CLAVE_RAMA, CLAVE_BASE) if isinstance(entrada.get(c), dict)]
    for d in dicts:
        ambitos.update(k for k, v in d.items() if isinstance(k, str) and isinstance(v, str) and v.strip())
    if any(isinstance(entrada.get(c), str) and entrada[c].strip() for c in (CLAVE_RAMA, CLAVE_BASE)):
        ambitos.add("")
    return sorted(ambitos)


def _comprobar(raiz: Path | None, rama_cfg: str, ruta: str) -> str:
    """Texto entre paréntesis para la línea de `size_baseline`."""
    try:
        validar_ruta_base(ruta)
        if raiz is None or not raiz.is_dir():
            return "code folder not found"
        if not _es_repo(raiz):
            return "not a git repository"
        if _git(raiz, "rev-parse", "--git-dir") is None:
            return "git is not available"
        rama = rama_principal(raiz, rama_cfg)
        if not rama:
            return "main branch not found"
        datos, error = _leer_blob(raiz, rama, ruta)
        if error:
            return f"could not check: {error}"
        return f"found in {rama}" if datos is not None else f"NOT FOUND in {rama}"
    except ErrorMemoria:
        return "invalid path"
    except Exception:  # noqa: BLE001 - doctor only informs
        return "could not check"


def lineas(entrada: dict, codigo: Path | None) -> list[str]:
    """Lines (already indented) for one project; empty when none of the options is configured."""
    out: list[str] = []
    for repo in _ambitos(entrada):
        prefijo = f"    repo {repo}: " if repo else "    "
        rama = opcion_repo(entrada, CLAVE_RAMA, repo)
        ruta = opcion_repo(entrada, CLAVE_BASE, repo)
        if rama:
            out.append(f"{prefijo}{CLAVE_RAMA}: {rama}")
        if ruta:
            raiz = codigo / repo if codigo and repo else codigo
            out.append(f"{prefijo}{CLAVE_BASE}: {ruta} ({_comprobar(raiz, rama, ruta)})")
    premortem = entrada.get(CLAVE_PREMORTEM)
    if premortem is not None:
        valido = premortem in ("on", "off")
        out.append(f"    {CLAVE_PREMORTEM}: " + (premortem if valido else f"{premortem!r} (invalid, treated as off)"))
    return out
