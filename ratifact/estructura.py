"""Calidad estructural al planificar: archivos de código grandes en `files` de create_task.

Cuenta las líneas en la rama principal (`main`, o `master`) leyéndola con git sin tocar el árbol de trabajo; si la raíz
no es un repositorio o el archivo no está en esa rama, cuenta el archivo en disco. Un archivo que no existe en ninguno
de los dos es nuevo y no avisa. Nunca lanza: ante cualquier error devuelve una lista vacía."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ratifact.config import _proyectos, _raiz
from ratifact.linea_base import CLAVE_RAMA, opcion_repo, rama_principal

UMBRAL_LINEAS = 500
EXTENSIONES_CODIGO = frozenset({".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".vue", ".html", ".css",
                                ".scss", ".go"})      # `.sql` queda fuera a propósito
RAMAS_PRINCIPALES = ("main", "master")


def _rutas(archivos: str) -> list[str]:
    """Rutas candidatas de un texto `files`: separa por comas, punto y coma y saltos de línea; quita acentos graves y
    texto entre paréntesis; descarta lo que no sea una ruta relativa, sin `..` ni globs, con extensión de código."""
    texto = re.sub(r"\([^)]*\)", "", archivos or "")
    salida: list[str] = []
    for item in re.split(r"[,;\n]", texto):
        ruta = item.replace("`", "").strip()
        if not ruta or Path(ruta).suffix.lower() not in EXTENSIONES_CODIGO:
            continue
        if ruta.startswith(("/", "\\", "~")) or Path(ruta).is_absolute() or ".." in Path(ruta).parts:
            continue
        if any(c in ruta for c in "*?[]{}"):
            continue
        if ruta not in salida:
            salida.append(ruta)
    return salida


def _lineas(datos: bytes) -> int:
    return datos.count(b"\n") + (1 if datos and not datos.endswith(b"\n") else 0)


def _git(raiz: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(raiz), *args],
                              capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None


def _rama_principal(raiz: Path, configurada: str = "") -> str | None:
    return rama_principal(raiz, configurada)


def _contar(raiz: Path, rama: str | None, ruta: str) -> int | None:
    """Líneas del archivo en la rama principal; si no está ahí, en disco; None si no existe en ninguno."""
    if rama:
        r = _git(raiz, "show", f"{rama}:./{ruta}")
        if r is not None and r.returncode == 0:
            return _lineas(r.stdout)
    destino = raiz / ruta
    if destino.is_file():
        return _lineas(destino.read_bytes())
    return None


def archivos_grandes(proyecto: str, repo: str, files: str) -> list[tuple[str, int]]:
    """(ruta, líneas) de cada archivo de código de `files` por encima de UMBRAL_LINEAS. Nunca lanza."""
    try:
        raiz = _raiz(proyecto)
        if repo:
            raiz = raiz / repo
        raiz = raiz.resolve()
        cfg_rama = opcion_repo(_proyectos().get(proyecto, {}), CLAVE_RAMA, repo)
        rama = _rama_principal(raiz, cfg_rama)
        grandes: list[tuple[str, int]] = []
        for ruta in _rutas(files):
            try:
                if not (raiz / ruta).resolve().is_relative_to(raiz):
                    continue
                n = _contar(raiz, rama, ruta)
            except (OSError, ValueError):
                continue
            if n is not None and n > UMBRAL_LINEAS:
                grandes.append((ruta, n))
        return grandes
    except Exception:
        return []


def avisos_archivos_grandes(proyecto: str, repo: str, files: str) -> str:
    """Una línea de aviso por archivo grande; vacío si no hay o si algo falla. Nunca lanza."""
    try:
        return "\n".join(f"⚠ Large file: {ruta} has {n} lines (threshold {UMBRAL_LINEAS}). Before running the task, "
                         "decide with the user: add a no-growth acceptance criterion with amend_task, or plan a "
                         "refactor task first." for ruta, n in archivos_grandes(proyecto, repo, files))
    except Exception:
        return ""
