"""Recorrido de archivos del proyecto respetando .gitignore (sin dependencias de herramientas MCP)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ratifact.config import CARPETAS_IGNORADAS, _es_repo


def _sin_enlaces(base: Path, ruta: Path) -> bool:
    """True si ningún segmento desde `base` (sin comprobar los padres de `base`) hasta `ruta` es un enlace simbólico."""
    actual = base
    for parte in ruta.relative_to(base).parts:
        actual = actual / parte
        if actual.is_symlink():
            return False
    return True


def _archivos_proyecto(base: Path, usar_git: bool = True, subruta: str = "",
                       incluir_enlaces: bool = True) -> list[Path]:
    """Archivos del proyecto respetando .gitignore: en un repo git usa `git ls-files` (versionados + nuevos no
    ignorados); si no, recorre la carpeta y, al encontrar un repo anidado (proyectos de varios repos), usa el
    .gitignore de ese repo. Siempre salta CARPETAS_IGNORADAS y nunca incluye .git.
    Con `subruta` limita el recorrido a esa subcarpeta relativa a `base`; con `incluir_enlaces=False` excluye todo
    enlace simbólico (carpeta `subruta`, carpetas intermedias y archivos)."""
    objetivo = base / subruta if subruta else base
    if not incluir_enlaces and subruta and not _sin_enlaces(base, objetivo):
        return []
    if not objetivo.is_dir():
        return []
    if usar_git and _es_repo(base):
        cmd = ["git", "-C", str(base), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        if subruta:
            cmd += ["--", subruta]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0:
            rutas = set()
            for crudo in r.stdout.split(b"\0"):
                if not crudo:
                    continue
                x = os.fsdecode(crudo)
                if CARPETAS_IGNORADAS.intersection(Path(x).parts[:-1]):
                    continue
                rutas.add(base / x)
            return sorted(p for p in rutas if (incluir_enlaces or _sin_enlaces(base, p)) and p.is_file())
    salida = []
    for actual, dirs, archivos in os.walk(objetivo):
        actual_p = Path(actual)
        if not incluir_enlaces:
            dirs[:] = [d for d in dirs if not (actual_p / d).is_symlink()]
        anidados = [d for d in dirs if usar_git and _es_repo(actual_p / d)]
        for d in anidados:
            salida += _archivos_proyecto(actual_p / d, usar_git=True, incluir_enlaces=incluir_enlaces)
        dirs[:] = sorted(d for d in dirs if d not in CARPETAS_IGNORADAS and d not in anidados)
        salida += [actual_p / a for a in sorted(archivos)
                   if a != ".lock" and (incluir_enlaces or not (actual_p / a).is_symlink())]
    return salida
