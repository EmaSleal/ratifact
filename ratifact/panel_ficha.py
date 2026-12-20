"""Data of the project page and the record page of `ratifact web`. Read-only and computed on every request. Nothing
in a URL is ever used as a file path: a project is looked up by its exact name in projects.json and a record by its
exact catalog id among the files the catalog lists, and a file (record or INDEX.md) that is a link pointing outside
the memory is never read."""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from ratifact import catalogo, panel_docs
from ratifact.panel_datos import Lectura, _archivo, _dentro, _leer_proyecto, _problema_memoria, _proyectos_config, de_lectura
from ratifact.registros import _normalizar_id

_ID_EXACTO = re.compile(r"(?:ADR|OBJ|P|T)-\d{3,}")
CERRADAS = ("merged", "discarded")


class Ficha(NamedTuple):
    proyecto: str
    motivo: str = ""             # why the project cannot be read (same reason as the inbox), or ""
    indice: str = ""             # INDEX.md as stored
    aviso_indice: str = ""       # why INDEX.md is not shown, or ""
    objetivos: list = []
    tareas: list = []
    pendientes: list = []
    decisiones: list = []
    documentos: int = 0
    aviso_documentos: str = ""


class Pagina(NamedTuple):
    proyecto: str
    id: str
    titulo: str = ""
    estado: str = ""
    texto: str = ""              # the whole file, frontmatter included, as stored
    motivo: str = ""             # why the record (or its project) cannot be shown, or ""


def _registrado(nombre: str) -> bool:
    proyectos = _proyectos_config()
    return isinstance(proyectos, dict) and nombre in proyectos


def _leer_texto(ruta: Path) -> str:
    """The file's text exactly as stored (no newline translation)."""
    return ruta.read_bytes().decode("utf-8")


def _indice(mem: Path) -> tuple[str, str]:
    """(INDEX.md text, "") or ("", why it is not shown)."""
    ruta = mem / "INDEX.md"
    if ruta.is_symlink() and not _dentro(mem, ruta):
        return "", "INDEX.md is a link pointing outside the memory; it is not shown."
    if not ruta.is_file():
        return "", "This project has no INDEX.md."
    try:
        return _leer_texto(ruta), ""
    except UnicodeDecodeError:
        return "", "INDEX.md is not valid UTF-8; it is not shown."
    except OSError as e:
        return "", f"INDEX.md could not be read ({type(e).__name__})."


def ficha(nombre: str, lectura: Lectura | None = None) -> Ficha | None:
    """Project page, or None if no project has exactly that name. With `lectura` (the request's read of every
    project) the records are not read again."""
    if not _registrado(nombre):
        return None
    leido = de_lectura(lectura, nombre) if lectura is not None else None
    mem, filas, motivo = leido or _leer_proyecto(nombre, ("OBJ", "T", "P", "ADR"))
    if mem is None:
        return Ficha(nombre, motivo)
    indice, aviso = _indice(mem)
    total_docs, aviso_docs = panel_docs.resumen(nombre, mem)
    return Ficha(nombre, "", indice, aviso,
                 [r for r in filas["OBJ"] if r.estado == "active"],
                 [r for r in filas["T"] if r.estado not in CERRADAS],
                 [r for r in filas["P"] if r.estado == "open"],
                 sorted(filas["ADR"], key=lambda r: r.estado != "proposed"),
                 total_docs, aviso_docs)


def _id_de_nombre(archivo: Path, prefijo: str) -> str:
    return _normalizar_id(re.match(rf"{prefijo}-\d+", archivo.name).group(0))


def _registro_leido(nombre: str, id_: str, lectura: Lectura) -> Pagina | None | bool:
    """The record page built from the request's read, None if the project is read and has no such record, or False
    if the project is not in `lectura` as readable (the caller then looks at the files, which says why)."""
    if nombre not in lectura.datos:
        return False
    mem, filas = lectura.datos[nombre]
    for r in filas[id_.split("-")[0]]:
        if r.id == id_:
            try:
                return Pagina(nombre, r.id, r.titulo, r.estado, _leer_texto(_archivo(mem, r)))
            except (OSError, UnicodeDecodeError) as e:
                return Pagina(nombre, r.id, r.titulo, r.estado,
                              motivo=f"This record could not be read ({type(e).__name__}).")
    return None


def registro(nombre: str, id_: str, lectura: Lectura | None = None) -> Pagina | None:
    """Record page, or None (404) if the project or the exact id does not exist, or if the record's file is a link
    pointing outside the memory. A project that cannot be read gives its reason; so does an unreadable record."""
    if not _ID_EXACTO.fullmatch(id_) or _normalizar_id(id_) != id_ or not _registrado(nombre):
        return None
    if lectura is not None:
        pagina = _registro_leido(nombre, id_, lectura)
        if pagina is not False:
            return pagina
    mem, motivo = _problema_memoria(nombre)
    if mem is None:
        return Pagina(nombre, id_, motivo=motivo)
    prefijo = id_.split("-")[0]
    carpeta = catalogo.TIPOS[prefijo][0]
    for archivo in catalogo._archivos_de(mem, prefijo):
        if not _dentro(mem, archivo):
            continue
        try:
            r = catalogo._registro_de_archivo(archivo, prefijo)
        except UnicodeDecodeError:
            if _id_de_nombre(archivo, prefijo) == id_:
                return Pagina(nombre, id_, motivo=f"This record is not valid UTF-8 ({carpeta}/{archivo.name}); "
                                                  "it cannot be shown.")
            continue
        except OSError:
            continue
        if r.id != id_:
            continue
        try:
            return Pagina(nombre, r.id, r.titulo, r.estado, _leer_texto(archivo))
        except (OSError, UnicodeDecodeError) as e:
            return Pagina(nombre, r.id, r.titulo, r.estado,
                          motivo=f"This record could not be read ({type(e).__name__}).")
    return None
