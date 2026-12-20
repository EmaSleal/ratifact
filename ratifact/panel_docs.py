"""Project documents of `ratifact web`: lists `.md` and `.txt` files in `.project/docs/`, `docs/` and `<repo>/docs/`
(multi-repo), respecting `.gitignore` and `CARPETAS_IGNORADAS`, excluding hidden files/folders inside `docs/` and
every symbolic link (the `docs` folder, any intermediate folder or the file itself). A document is opened ONLY by
exact match of registered project and relative path against that list — nothing from a URL ever builds a file path."""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from ratifact import config
from ratifact.panel_datos import _problema_memoria, _proyectos_config
from ratifact.recorrido import _archivos_proyecto

EXT_DOCS = frozenset({".md", ".txt"})


class EntradaDoc(NamedTuple):
    ruta: str        # relative path shown and matched: ".project/docs/…", "docs/…" or "<repo>/docs/…"
    archivo: Path


class ListaDocs(NamedTuple):
    proyecto: str
    grupos: list[tuple[str, list[str]]] = []
    total: int = 0
    motivo: str = ""             # why the project's memory cannot be read, or ""
    aviso_codigo: str = ""       # why code documents could not be read, or ""
    ilegibles_nombre: int = 0    # files skipped because their name is not valid UTF-8


class PaginaDoc(NamedTuple):
    proyecto: str
    ruta: str
    texto: str = ""
    motivo: str = ""


def _nombre_utf8(texto: str) -> bool:
    try:
        texto.encode("utf-8", errors="strict")
        return True
    except UnicodeEncodeError:
        return False


def _registrado(nombre: str) -> bool:
    proyectos = _proyectos_config()
    return isinstance(proyectos, dict) and nombre in proyectos


def _clave_carpeta(carpeta: str) -> tuple[int, str]:
    """Stable folder order: internal `.project/docs` first, then root `docs`, then `<repo>/docs` alphabetically."""
    mem_docs = f"{config.MEM}/docs"
    if carpeta == mem_docs or carpeta.startswith(mem_docs + "/"):
        return (0, carpeta)
    if carpeta == "docs" or carpeta.startswith("docs/"):
        return (1, carpeta)
    return (2, carpeta)


def _docs_en(base: Path, prefijo: str, usar_git: bool = True) -> tuple[list[EntradaDoc], int]:
    """Valid `.md`/`.txt` documents under `base/docs`, and count of non-UTF-8 file names skipped."""
    carpeta = base / "docs"
    if carpeta.is_symlink() or not carpeta.is_dir():
        return [], 0
    entradas: list[EntradaDoc] = []
    mal_nombre = 0
    for archivo in _archivos_proyecto(base, usar_git=usar_git, subruta="docs", incluir_enlaces=False):
        if archivo.is_symlink():
            continue
        rel = archivo.relative_to(carpeta)
        partes = rel.parts
        if any(p.startswith(".") for p in partes):
            continue
        if archivo.suffix.lower() not in EXT_DOCS:
            continue
        rel_posix = rel.as_posix()
        if not _nombre_utf8(rel_posix):
            mal_nombre += 1
            continue
        entradas.append(EntradaDoc(f"{prefijo}/{rel_posix}", archivo))
    return entradas, mal_nombre


def _entradas_proyecto(nombre: str, mem: Path) -> tuple[list[EntradaDoc], str, int]:
    """(sorted document entries, code-warning or "", count of non-UTF-8 names skipped)."""
    entradas, mal_nombre = _docs_en(mem, f"{config.MEM}/docs", usar_git=True)
    aviso_codigo = ""
    try:
        raiz = config._raiz(nombre, verificar_existe=False)
    except (config.ErrorMemoria, KeyError, TypeError, ValueError, AttributeError):
        aviso_codigo = "Code folder could not be read; only internal memory documents are shown."
        raiz = None
    if raiz is not None:
        if not raiz.is_dir():
            aviso_codigo = "Code folder not found; only internal memory documents are shown."
        else:
            docs_raiz, malos = _docs_en(raiz, "docs", usar_git=True)
            entradas.extend(docs_raiz)
            mal_nombre += malos
            if not config._es_repo(raiz):
                try:
                    hijos = sorted(raiz.iterdir(), key=lambda p: p.name)
                except OSError:
                    aviso_codigo = "Code folder could not be read; only internal memory documents are shown."
                    hijos = []
                for hijo in hijos:
                    if hijo.is_symlink() or not hijo.is_dir() or not config._es_repo(hijo):
                        continue
                    if not _nombre_utf8(hijo.name):
                        mal_nombre += 1
                        continue
                    docs_repo, malos = _docs_en(hijo, f"{hijo.name}/docs", usar_git=True)
                    entradas.extend(docs_repo)
                    mal_nombre += malos
    entradas.sort(key=lambda e: (_clave_carpeta(e.ruta.rsplit("/", 1)[0]), e.ruta))
    return entradas, aviso_codigo, mal_nombre


def resumen(nombre: str, mem: Path) -> tuple[int, str]:
    """Total documents and code warning for the project page."""
    entradas, aviso_codigo, _ = _entradas_proyecto(nombre, mem)
    return len(entradas), aviso_codigo


def listar(nombre: str) -> ListaDocs | None:
    """Documents page of a registered project, or None (404) if no project has exactly that name."""
    if not _registrado(nombre):
        return None
    mem, motivo = _problema_memoria(nombre)
    if mem is None:
        return ListaDocs(nombre, motivo=motivo)
    entradas, aviso_codigo, mal_nombre = _entradas_proyecto(nombre, mem)
    por_carpeta: dict[str, list[str]] = {}
    for e in entradas:
        carpeta = e.ruta.rsplit("/", 1)[0]
        por_carpeta.setdefault(carpeta, []).append(e.ruta)
    grupos = list(por_carpeta.items())
    return ListaDocs(nombre, grupos, len(entradas), "", aviso_codigo, mal_nombre)


def documento(nombre: str, ruta: str) -> PaginaDoc | None:
    """Single document page, opened ONLY if `(nombre, ruta)` matches an entry in `listar(nombre)`."""
    if not _registrado(nombre):
        return None
    mem, motivo = _problema_memoria(nombre)
    if mem is None:
        return None
    entradas, _, _ = _entradas_proyecto(nombre, mem)
    archivo = {e.ruta: e.archivo for e in entradas}.get(ruta)
    if archivo is None or archivo.is_symlink():
        return None
    try:
        texto = archivo.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return PaginaDoc(nombre, ruta, motivo="This document is not valid UTF-8; it cannot be shown.")
    except OSError as e:
        return PaginaDoc(nombre, ruta, motivo=f"This document could not be read ({type(e).__name__}).")
    return PaginaDoc(nombre, ruta, texto=texto)
