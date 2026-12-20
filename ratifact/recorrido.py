"""Recorrido de archivos del proyecto respetando .gitignore (sin dependencias de herramientas MCP)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ratifact.config import CARPETAS_IGNORADAS, _es_repo


def _archivos_proyecto(base: Path, usar_git: bool = True) -> list[Path]:
    """Archivos del proyecto respetando .gitignore: en un repo git usa `git ls-files` (versionados + nuevos no
    ignorados); si no, recorre la carpeta y, al encontrar un repo anidado (proyectos de varios repos), usa el
    .gitignore de ese repo. Siempre salta CARPETAS_IGNORADAS y nunca incluye .git."""
    if not base.is_dir():
        return []
    if usar_git and _es_repo(base):
        r = subprocess.run(["git", "-C", str(base), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            rutas = {base / x for x in r.stdout.split("\0")
                     if x and not CARPETAS_IGNORADAS.intersection(Path(x).parts[:-1])}
            return sorted(p for p in rutas if p.is_file())
    salida = []
    for actual, dirs, archivos in os.walk(base):
        anidados = [d for d in dirs if usar_git and _es_repo(Path(actual) / d)]
        for d in anidados:
            salida += _archivos_proyecto(Path(actual) / d)
        dirs[:] = sorted(d for d in dirs if d not in CARPETAS_IGNORADAS and d not in anidados)
        salida += [Path(actual) / a for a in sorted(archivos) if a != ".lock"]
    return salida
