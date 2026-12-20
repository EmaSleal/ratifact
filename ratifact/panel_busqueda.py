"""Cross-project read-only search for `ratifact web`: searches every registered project on demand (no index, no
cache) across records of every status (id, title and content), INDEX.md and the documents listed by `panel_docs`.
Literal phrase match, case- and accent-insensitive, compiled into a regex so real memories and docs are scanned
well under 1 second without normalizing every file character by character."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

from ratifact import catalogo, config, panel_docs, registros
from ratifact.panel_datos import Aviso, _dentro, _problema_memoria, _proyectos_config
from ratifact.plurales import contar

MIN_CONSULTA = 2
MAX_CONSULTA = 200
TOPE_POR_PROYECTO = 20
TOPE_FRAGMENTO = 200

_ID_CONSULTA = re.compile(r"(?:ADR|OBJ|P|T)-\d+", re.IGNORECASE)
_FRONTMATTER = re.compile(r"^---\n(.*?)\n---\n?", re.S)


def _tabla_equivalencias() -> dict[str, str]:
    """Maps each ASCII base letter to the regex character class of its accented variants."""
    grupos: dict[str, set[str]] = {}
    for inicio, fin in ((0x00C0, 0x0250), (0x1E00, 0x1F00)):
        for cp in range(inicio, fin):
            ch = chr(cp)
            base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)).lower()
            if len(base) == 1 and base.isascii() and base.isalpha():
                grupos.setdefault(base, {base}).add(ch.lower())
    return {k: "".join(sorted(v)) for k, v in grupos.items()}


_EQUIV = _tabla_equivalencias()


class Resultado(NamedTuple):
    proyecto: str
    clase: str          # "registro" | "indice" | "documento"
    id_o_ruta: str
    titulo: str
    estado: str
    fragmento: str
    prioridad: int      # 0 = exact id, 1 = title or file name, 2 = content only


class GrupoResultados(NamedTuple):
    proyecto: str
    filas: list[Resultado]
    total: int
    omitidos: int


class Busqueda(NamedTuple):
    consulta: str
    grupos: list[GrupoResultados] = []
    avisos: list[Aviso] = []
    error: str = ""
    error_config: str = ""
    buscado: bool = False
    omitidos_ilegibles: int = 0
    omitidos_tamano: int = 0


def _patron(consulta: str) -> re.Pattern:
    """Case- and accent-insensitive literal phrase regex (handles NFC and NFD text)."""
    partes = []
    for c in unicodedata.normalize("NFD", consulta):
        if unicodedata.combining(c):
            continue
        cl = c.lower()
        if cl in _EQUIV:
            partes.append(f"(?:[{re.escape(_EQUIV[cl])}][\u0300-\u036f]*)")
        else:
            partes.append(re.escape(c))
    return re.compile("".join(partes), re.IGNORECASE)


def _fragmento(linea: str, patron: re.Pattern, tope: int = TOPE_FRAGMENTO) -> str:
    """Up to `tope` characters of `linea.strip()`, guaranteed to include the first match of `patron`."""
    limpia = linea.strip()
    if len(limpia) <= tope:
        return limpia
    m = patron.search(limpia)
    if not m:
        return limpia[:tope - 1] + "…"
    ini, fin = m.start(), m.end()
    if fin - ini > tope - 2:
        return limpia[ini:min(len(limpia), ini + tope)]
    if fin <= tope - 1:
        return limpia[:tope - 1] + "…"
    if len(limpia) - ini <= tope - 1:
        return "…" + limpia[len(limpia) - (tope - 1):]
    ventana = tope - 2
    a = max(0, ini - (ventana - (fin - ini)) // 2)
    b = a + ventana
    if b > len(limpia):
        b = len(limpia)
        a = b - ventana
    return "…" + limpia[a:b] + "…"


def _primera_linea(texto: str, patron: re.Pattern) -> str:
    for linea in texto.splitlines():
        if patron.search(linea):
            return _fragmento(linea, patron)
    return ""


def _leer_acotado(archivo: Path) -> tuple[str | None, str]:
    """(text, "") or (None, "tamano" | "ilegible")."""
    try:
        if archivo.stat().st_size > config.LIMITE_ARCHIVO_BUSQUEDA:
            return None, "tamano"
        return archivo.read_bytes().decode("utf-8"), ""
    except (UnicodeDecodeError, OSError):
        return None, "ilegible"


def _meta_registro(texto: str, archivo: Path, prefijo: str) -> tuple[str, str, str]:
    """(normalized id, title, status) from a record's text already in memory."""
    meta: dict[str, str] = {}
    m = _FRONTMATTER.match(texto)
    if m:
        for linea in m.group(1).splitlines():
            if ":" in linea:
                k, v = linea.split(":", 1)
                meta[k.strip()] = v.strip()
    id_crudo = meta.get("id") or re.match(rf"{prefijo}-\d+", archivo.name).group(0)
    return registros._normalizar_id(id_crudo), meta.get("title") or meta.get("topic", ""), meta.get("status", "")


def _buscar_registros(nombre: str, mem: Path, patron: re.Pattern,
                      id_objetivo: str) -> tuple[list[Resultado], int, int]:
    filas: list[Resultado] = []
    ilegibles = grandes = 0
    for prefijo in catalogo.TIPOS:
        for archivo in catalogo._archivos_de(mem, prefijo):
            if not _dentro(mem, archivo):
                continue
            if not panel_docs._nombre_utf8(archivo.name):
                ilegibles += 1
                continue
            texto, fallo = _leer_acotado(archivo)
            if fallo == "tamano":
                grandes += 1
                continue
            if fallo:
                ilegibles += 1
                continue
            id_, titulo, estado = _meta_registro(texto, archivo, prefijo)
            es_id = bool(id_objetivo and id_ == id_objetivo)
            es_titulo = bool(patron.search(titulo))
            if not es_id and not es_titulo and not patron.search(texto):
                continue
            prioridad = 0 if es_id else (1 if es_titulo else 2)
            frag = _primera_linea(texto, patron)
            if es_id and not frag:
                frag = _primera_linea(texto, re.compile(re.escape(id_), re.IGNORECASE))
            filas.append(Resultado(nombre, "registro", id_, titulo, estado, frag, prioridad))
    return filas, ilegibles, grandes


def _buscar_proyecto(nombre: str, patron: re.Pattern,
                     id_objetivo: str) -> tuple[list[Resultado], list[str], int, int]:
    mem, motivo = _problema_memoria(nombre)
    if mem is None:
        return [], [motivo], 0, 0
    filas, ilegibles, grandes = _buscar_registros(nombre, mem, patron, id_objetivo)
    motivos: list[str] = []
    idx = mem / "INDEX.md"
    if idx.is_symlink() and not _dentro(mem, idx):
        motivos.append("INDEX.md is a link pointing outside the memory (skipped)")
    elif idx.is_file():
        texto, fallo = _leer_acotado(idx)
        if fallo == "tamano":
            grandes += 1
        elif fallo:
            ilegibles += 1
        else:
            es_nombre = bool(patron.search("INDEX.md"))
            if es_nombre or patron.search(texto):
                frag = _primera_linea(texto, patron)
                filas.append(Resultado(nombre, "indice", "INDEX.md", "", "", frag, 1 if es_nombre else 2))
    entradas, aviso_codigo, mal_nombre = panel_docs._entradas_proyecto(nombre, mem)
    if aviso_codigo:
        motivos.append("code folder not found; code documents were not searched"
                       if "not found" in aviso_codigo
                       else "code folder could not be read; code documents were not searched")
    ilegibles += mal_nombre
    for e in entradas:
        if e.archivo.is_symlink():
            continue
        texto, fallo = _leer_acotado(e.archivo)
        if fallo == "tamano":
            grandes += 1
            continue
        if fallo:
            ilegibles += 1
            continue
        es_nombre = bool(patron.search(e.archivo.name))
        if es_nombre or patron.search(texto):
            frag = _primera_linea(texto, patron)
            filas.append(Resultado(nombre, "documento", e.ruta, "", "", frag, 1 if es_nombre else 2))
    filas.sort(key=lambda r: r.prioridad)
    if ilegibles:
        motivos.append(f"{contar(ilegibles, 'unreadable file')} skipped")
    if grandes:
        motivos.append(f"{contar(grandes, 'file')} over the size limit skipped")
    return filas, motivos, ilegibles, grandes


def buscar(consulta_cruda: str | None, error_consulta: str = "") -> Busqueda:
    """Validates `consulta_cruda` and searches every registered project."""
    if error_consulta:
        return Busqueda("", error=error_consulta)
    consulta = (consulta_cruda or "").strip()
    if "\x00" in consulta:
        return Busqueda("", error="Invalid search query.")
    if len(consulta) < MIN_CONSULTA:
        return Busqueda(consulta, error="Enter at least 2 characters to search.")
    if len(consulta) > MAX_CONSULTA:
        return Busqueda(consulta[:MAX_CONSULTA], error="Query is too long (maximum 200 characters).")
    proyectos = _proyectos_config()
    if isinstance(proyectos, str):
        return Busqueda(consulta, error_config=proyectos, buscado=True)
    patron = _patron(consulta)
    id_objetivo = registros._normalizar_id(consulta) if _ID_CONSULTA.fullmatch(consulta) else ""
    if id_objetivo and id_objetivo.lower() != consulta.lower():
        patron = re.compile(rf"(?:{patron.pattern})|\b{re.escape(id_objetivo)}\b", re.IGNORECASE)
    grupos: list[GrupoResultados] = []
    avisos: list[Aviso] = []
    total_ilegibles = total_grandes = 0
    for nombre in sorted(proyectos):
        filas, motivos, ilegibles, grandes = _buscar_proyecto(nombre, patron, id_objetivo)
        total_ilegibles += ilegibles
        total_grandes += grandes
        if motivos:
            avisos.append(Aviso(nombre, "; ".join(motivos)))
        if filas:
            grupos.append(GrupoResultados(nombre, filas[:TOPE_POR_PROYECTO], len(filas),
                                          max(len(filas) - TOPE_POR_PROYECTO, 0)))
    return Busqueda(consulta, grupos, avisos, "", "", True, total_ilegibles, total_grandes)
