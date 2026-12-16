"""Herramientas de documentos: read_document, create_document, update_document y update_index."""
from __future__ import annotations

from ratifact.app import _ejecutar, herramienta
from ratifact.catalogo import _resolver_id
from ratifact.config import EXT_TEXTO, LIMITE_INDICE, LIMITE_LECTURA, MEM, ErrorMemoria, _mem, _ruta_segura
from ratifact.esquema import _bloqueo
from ratifact.registros import _commit, _escribir_atomico, _leer_registro
from ratifact.vocabulario import MODOS_V0, TAREAS


@herramienta
def read_document(project: str, path: str, from_line: int = 1, to_line: int = 0) -> str:
    """Reads a project text file, optionally a line range (1-based, inclusive).
    Also accepts a memory record id ("T-24", "tasks/T-024.md", "ADR-NNN-slug.md"): if the path does not exist, it
    reads the real record and prepends the line "(→ .project/<folder>/<file>)".
    A task file read whole (no range) returns the read_task brief (spec, amendments, the latest relevant block)
    preceded by a line saying how to get the full file: call again with an explicit range (from_line=1,
    to_line=<last line>). Any explicit range reads the file as is, and so do all other files."""
    proyecto, ruta, desde_linea, hasta_linea = project, path, from_line, to_line

    def f():
        p = _ruta_segura(proyecto, ruta)
        aviso = ""
        if p.is_dir():
            raise ErrorMemoria(f"{ruta} is a folder; to see its content use list_documents(\"{proyecto}\", "
                               f"\"{ruta.rstrip('/')}\").")
        if not p.is_file():
            real = _resolver_id(proyecto, ruta)
            if real is None:
                raise ErrorMemoria(f"{ruta} does not exist.")
            p, aviso = real, f"(→ {MEM}/{real.relative_to(_mem(proyecto)).as_posix()})\n"
        try:
            lineas = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            raise ErrorMemoria(f"{ruta} is not a text file (e.g. .docx, .pdf or an image); "
                               "ask the user to open or convert it.")
        if desde_linea == 1 and hasta_linea == 0 and p.resolve().parent == (_mem(proyecto) / TAREAS).resolve():
            from ratifact.herramientas.tareas_brief import read_task    # lazy: avoids a circular import
            id_ = _leer_registro(p)[0].get("id", "")
            return (f"Task file: showing the read_task brief. For the full file, call read_document with an "
                    f"explicit range (from_line=1, to_line={len(lineas)}).\n"
                    + read_task.__wrapped__(proyecto, id_))
        fin = hasta_linea if hasta_linea > 0 else len(lineas)
        texto = "\n".join(lineas[max(desde_linea, 1) - 1:fin])
        if len(texto) > LIMITE_LECTURA:
            texto = texto[:LIMITE_LECTURA] + f"\n(… truncated; {len(lineas)} lines in total, ask for a range)"
        return aviso + texto
    return _ejecutar(f)


def _escribir_documento(proyecto: str, ruta: str, contenido: str, nuevo: bool, anexar: bool, motivo: str) -> str:
    p = _ruta_segura(proyecto, ruta, escribir=True)
    if p.suffix not in EXT_TEXTO:
        raise ErrorMemoria("Text files only; binary files are produced by the coding agent.")
    with _bloqueo(proyecto):
        if nuevo and p.exists():
            raise ErrorMemoria(f"{ruta} already exists; to modify it use update_document.")
        if not nuevo and not p.exists():
            raise ErrorMemoria(f"{ruta} does not exist; to create it use create_document.")
        final = (p.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + contenido) if anexar else contenido
        _escribir_atomico(p, final if final.endswith("\n") else final + "\n")
        accion = "crear" if nuevo else ("anexar" if anexar else "reemplazar")
        sha = _commit(proyecto, [p], f"{accion} {ruta}" + (f" — {motivo}" if motivo else ""))
        modo = "create" if nuevo else ("append" if anexar else "replace")
        return f"{ruta} saved ({modo}) · commit {sha}"


@herramienta
def create_document(project: str, path: str, content: str, reason: str = "") -> str:
    """Creates a NEW text file in an allowed area (by default .project/ and docs/). Fails if it already exists.
    Separate from update_document so the user can require approval for creating files."""
    return _ejecutar(lambda: _escribir_documento(project, path, content, True, False, reason))


@herramienta
def update_document(project: str, path: str, content: str, mode: str = "replace", reason: str = "") -> str:
    """Modifies an EXISTING text file in an allowed area. mode: 'replace' | 'append'.
    To create a new file use create_document."""
    def f():
        modo = MODOS_V0.get(mode.strip().lower(), mode.strip().lower())   # 'reemplazar'/'anexar' hasta 1.1
        if modo not in ("replace", "append"):
            raise ErrorMemoria("Invalid mode: 'replace' or 'append' (to create a file, use create_document).")
        return _escribir_documento(project, path, content, False, modo == "append", reason)
    return _ejecutar(f)


@herramienta
def update_index(project: str, content: str) -> str:
    """Rewrites INDEX.md (the project's executive summary). It must be a regenerated SUMMARY, not an
    accumulation; limit ~6000 characters."""
    def f():
        if len(content) > LIMITE_INDICE:
            raise ErrorMemoria(f"INDEX.md exceeds {LIMITE_INDICE} characters ({len(content)}). Summarize more.")
        with _bloqueo(project):
            p = _mem(project) / "INDEX.md"
            _escribir_atomico(p, content.rstrip("\n") + "\n")
            return f"INDEX.md updated · commit {_commit(project, [p], 'actualizar INDEX')}"
    return _ejecutar(f)
