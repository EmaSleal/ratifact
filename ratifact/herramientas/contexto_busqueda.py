"""Herramientas de búsqueda y listado: search y list_documents."""
from __future__ import annotations

from ratifact.app import _ejecutar, herramienta
from ratifact.busqueda import _resultados
from ratifact.catalogo import _es_carpeta_de_registros, _linea_compacta, _registros_en
from ratifact.config import MEM, ErrorMemoria, _mem, _raiz, _ruta_segura
from ratifact.listado import _listado
from ratifact.recorrido import _archivos_proyecto


@herramienta
def search(project: str, query: str, max_results: int = 20) -> str:
    """Searches text (case-insensitive) in the project's text files and returns snippets with path and line. Use
    it before reading whole documents.
    Memory records come first ("ID · status · title (path)"): the one whose id is `query` (e.g. "T-1", "adr-20")
    and up to 5 whose title contains it at the start of a word; then memory lines and code lines, sharing the rest
    equally. In each section, files whose name contains `query` at the start of a word or camelCase part come first
    (if no line matches: "path: (file name matches)"), and one line per file is shown before repeating files.
    `max_results` counts every line; if something is left out, the last line says how many lines (and files) per
    section."""
    proyecto, texto, max_resultados = project, query, max_results

    def f():
        raiz, mem = _raiz(proyecto), _mem(proyecto)
        codigo = [p for p in _archivos_proyecto(raiz) if p != mem and mem not in p.parents]
        return _resultados(proyecto, texto, max_resultados, (mem, MEM + "/", _archivos_proyecto(mem, usar_git=False)),
                           (raiz, "", codigo))
    return _ejecutar(f)


@herramienta
def list_documents(project: str, folder: str = "docs", include_closed: bool = False) -> str:
    """Lists files (with size) under a project folder.
    In .project/decisions, objectives, pending and tasks it lists one record per line: "ID · status · title" (title cut at 100
    characters with "…", no path; pass the ID to read_document). Other files in those folders show path and size.
    In .project/tasks each line is "ID · status · branch · title" ("branch in repo/" in multi-repo projects) and only
    open tasks are listed; `include_closed=True` also lists merged and discarded ones (only valid for that folder).
    If the full listing is too large, it is summarized by levels: unexpanded folders with their file count
    ("module/ (38 files)"); ask for a more specific `folder` to see the detail."""
    proyecto, carpeta, cerradas = project, folder, include_closed

    return _ejecutar(lambda: _listar(proyecto, carpeta, cerradas))


def _listar(proyecto: str, carpeta: str, cerradas: bool = False) -> str:
    base = _ruta_segura(proyecto, carpeta)
    prefijo = _es_carpeta_de_registros(carpeta)
    if cerradas and prefijo != "T":
        raise ErrorMemoria("`include_closed` only applies to the tasks folder (.project/tasks); "
                           f"'{carpeta}' has no closed tasks to include.")
    en_memoria = carpeta.split("/")[0] == MEM
    repo = _mem(proyecto) if en_memoria else _raiz(proyecto)
    archivos = [p for p in _archivos_proyecto(repo, usar_git=not en_memoria) if p == base or base in p.parents]
    if prefijo:
        registros = _registros_en(proyecto, prefijo)
        vistos = {r.ruta.rsplit("/", 1)[1] for r in registros}
        otros = [f"{carpeta.rstrip('/')}/{p.relative_to(base)}  ({p.stat().st_size} B)" for p in archivos
                 if p.relative_to(base).as_posix() not in vistos]
        if prefijo == "T" and not cerradas:
            abiertas = [r for r in registros if r.estado not in ("merged", "discarded")]
            if registros and not abiertas and not otros:
                return "(no open tasks; include_closed=True also lists the closed ones)"
            registros = abiertas
        return "\n".join([_linea_compacta(r) for r in registros] + otros) or "(empty)"
    entradas = [(p.relative_to(base).as_posix(), p.stat().st_size) for p in archivos]
    return _listado(carpeta, entradas) or "(empty)"
