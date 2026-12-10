"""Rutas que no dependen de projects.json (sin importar nada de ratifact): configuración nueva y vieja, log de
telemetría por defecto (XDG, fuera del paquete) y de dónde corre el paquete (instalación fija o copia de trabajo, y el
repositorio de origen). Todas se calculan en cada llamada, con el entorno de ese momento."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

SUFIJO_RESPALDO = ".bak-v1"     # ratifact upgrade renombra el projects.json viejo a projects.json.bak-v1 (ADR-029)


def config_nueva() -> Path:
    return Path.home() / ".config" / "ratifact" / "projects.json"


def config_vieja() -> Path:
    return Path.home() / ".config" / "memoria-proyectos" / "projects.json"


def respaldo(config: Path) -> Path:
    return config.with_name(config.name + SUFIJO_RESPALDO)


def estado() -> Path:
    """$XDG_STATE_HOME/ratifact (por defecto ~/.local/state/ratifact)."""
    return Path(os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")).expanduser() / "ratifact"


def log_por_defecto() -> Path:
    """$XDG_STATE_HOME/ratifact/uso.jsonl (por defecto ~/.local/state/ratifact/uso.jsonl): nunca dentro del paquete."""
    return estado() / "uso.jsonl"


def respaldos() -> Path:
    """Where `ratifact install` backs up files that live inside a repository (T-013): never next to them."""
    return estado() / "backups"


def _paquete() -> Path:
    return Path(__file__).resolve().parent


def _es_proyecto_ratifact(pyproject: Path) -> bool:
    """¿`pyproject` declara `[project].name == "ratifact"`? Compatible con Python 3.10 sin tomli."""
    try:
        texto = pyproject.read_text(encoding="utf-8")
    except OSError:
        return False
    for modulo in ("tomllib", "tomli"):
        try:
            datos = __import__(modulo).loads(texto)
            return datos.get("project", {}).get("name") == "ratifact"
        except ModuleNotFoundError:
            continue
        except ValueError:
            return False
    en_project = False
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia.startswith("["):
            en_project = limpia == "[project]"
        elif en_project and re.match(r'^name\s*=\s*(?:"ratifact"|\'ratifact\')\s*(?:#.*)?$', limpia):
            return True
    return False


def es_copia_de_trabajo(paquete: Path | None = None) -> bool:
    """¿El paquete corre desde el repositorio (pyproject.toml de ratifact y ratifact/__init__.py) y no instalado?"""
    raiz = (paquete or _paquete()).parent
    pyproject = raiz / "pyproject.toml"
    return pyproject.is_file() and (raiz / "ratifact" / "__init__.py").is_file() and _es_proyecto_ratifact(pyproject)


def origen(paquete: Path | None = None) -> Path | None:
    """Repositorio de donde viene el código: la copia de trabajo misma o, en una instalación fija (`uv tool install
    <ruta>`), la carpeta que registró el instalador en direct_url.json (PEP 610). None si no se sabe."""
    paquete = paquete or _paquete()
    if es_copia_de_trabajo(paquete):
        return paquete.parent
    try:
        from importlib.metadata import PackageNotFoundError, distribution
        try:
            datos = json.loads(distribution("ratifact").read_text("direct_url.json") or "{}")
        except PackageNotFoundError:
            return None
    except (ValueError, OSError):
        return None
    url = urlparse(datos.get("url", ""))
    ruta = Path(unquote(url.path)) if url.scheme == "file" else None
    return ruta if ruta and ruta.is_dir() else None


def log_viejo(paquete: Path | None = None) -> Path | None:
    """<repo>/logs/uso.jsonl, donde escribía el servidor antes de T-012 (None si no se conoce el repositorio)."""
    repo = origen(paquete)
    return repo / "logs" / "uso.jsonl" if repo else None
