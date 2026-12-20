"""Catálogo de la memoria (ADR-022): id, tipo, título, estado y ruta de cada registro de .project/decisions,
pending y tasks, leído del frontmatter en cada llamada. No se guarda nada en disco: sin índice, sin caché, sin
watcher. Alimenta la resolución de ids de leer_documento, el listado de registros, los resultados de buscar y
los pendientes abiertos de obtener_contexto."""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

from ratifact import registros as _registros
from ratifact.config import MEM, ErrorMemoria, _mem
from ratifact.registros import _buscar_registro, _clave_id, _leer_registro, _normalizar_id
from ratifact.vocabulario import DECISIONES, OBJETIVOS, PENDIENTES, TAREAS

# prefijo del id → (carpeta de la memoria, tipo)
TIPOS = {"ADR": (DECISIONES, "decision"), "OBJ": (OBJETIVOS, "objective"),
         "P": (PENDIENTES, "pending"), "T": (TAREAS, "task")}
CARPETAS = {carpeta: prefijo for prefijo, (carpeta, _) in TIPOS.items()}


class Registro(NamedTuple):
    id: str
    tipo: str
    titulo: str
    estado: str
    ruta: str        # relativa al proyecto: ".project/<carpeta>/<archivo>"
    fecha: str = ""  # fecha de creación del frontmatter (AAAA-MM-DD)
    kind: str = ""   # clase GTD del pendiente: actionable | waiting | incubated | ""
    next: str = ""   # siguiente acción / qué se espera / versión objetivo
    review: str = "" # fecha de revisión (AAAA-MM-DD) cuando waiting trae sufijo review:
    metric: str = "" # métrica del objetivo (OBJ-NNN)
    branch: str = "" # rama de la tarea (T-NNN)
    repo: str = ""   # repositorio de la tarea en proyectos de varios repos
    objective: str = ""  # objetivo al que apunta la tarea (OBJ-NNN) tal como está escrito; sin normalizar


def _archivos_de(mem: Path, prefijo: str) -> list[Path]:
    """Record files of one type ("<PREFIX>-<number>…md"), in numeric id order."""
    d = mem / TIPOS[prefijo][0]
    archivos = sorted(d.glob(f"{prefijo}-*.md"), key=lambda a: _clave_id(a.name)) if d.is_dir() else []
    return [p for p in archivos if re.match(rf"{prefijo}-\d+", p.name)]


def _registro_de_archivo(p: Path, prefijo: str) -> Registro:
    """Catalog entry of one record file (UnicodeDecodeError/OSError if it cannot be read)."""
    carpeta, tipo = TIPOS[prefijo]
    meta, _ = _leer_registro(p)
    id_ = _normalizar_id(meta.get("id") or re.match(rf"{prefijo}-\d+", p.name).group(0))
    return Registro(id_, tipo, meta.get("title") or meta.get("topic", ""), meta.get("status", ""),
                    f"{MEM}/{carpeta}/{p.name}", meta.get("date", ""),
                    meta.get("kind", ""), meta.get("next", ""), meta.get("review", ""),
                    meta.get("metric", ""), meta.get("branch", ""), meta.get("repo", ""),
                    meta.get("objective", ""))


def _registros_de(mem: Path, prefijo: str) -> list[Registro]:
    return [_registro_de_archivo(p, prefijo) for p in _archivos_de(mem, prefijo)]


def _catalogo(proyecto: str) -> list[Registro]:
    """Todos los registros del proyecto (decisiones, pendientes, tareas), cada tipo en orden numérico de id."""
    mem = _mem(proyecto)
    return [r for prefijo in TIPOS for r in _registros_de(mem, prefijo)]


def _linea(r: Registro, separador: str = " ") -> str:
    return f"{r.id} · {r.estado} · {r.titulo}{separador}({r.ruta})"


TOPE_TEMA = 100   # caracteres del tema de un pendiente en el arranque; más largo se corta a 99 + "…"


def _titulo_acotado(titulo: str) -> str:
    """Título con tope de TOPE_TEMA caracteres: si es más largo, los primeros 99 + "…"."""
    return titulo if len(titulo) <= TOPE_TEMA else titulo[:TOPE_TEMA - 1] + "…"


def _linea_compacta(r: Registro) -> str:
    """Línea de list_documents para un registro (ADR-055): "ID · status · título acotado", sin ruta. Las tareas
    agregan la rama (y el repo en proyectos de varios repos): "ID · status · rama in repo/ · título"."""
    if r.tipo == "task":
        rama = (r.branch or "-") + (f" in {r.repo}/" if r.repo else "")
        return f"{r.id} · {r.estado} · {rama} · {_titulo_acotado(r.titulo)}"
    return f"{r.id} · {r.estado} · {_titulo_acotado(r.titulo)}"


def _revision_vencida(review: str, hoy: _dt.date) -> bool:
    if not review:
        return False
    try:
        return _dt.date.fromisoformat(review.strip()) < hoy
    except ValueError:
        return False


def _bloque_objetivos(proyecto: str) -> str:
    """Objetivos activos para get_context (ADR-065): una línea por objetivo en orden numérico de id, con título y
    métrica acotados a TOPE_TEMA. Vacío si no hay objetivos activos."""
    activos = [r for r in _registros_en(proyecto, "OBJ") if r.estado == "active"]
    if not activos:
        return ""
    lineas = [f"# Objectives ({len(activos)})"]
    for r in activos:
        lineas.append(f"- {r.id} · {_titulo_acotado(r.titulo)} → {_titulo_acotado(r.metric)}")
    return "\n".join(lineas)


def _validar_objetivo_activo(proyecto: str, objetivo: str) -> str:
    """Valida el parámetro opcional `objective` de create_task (ADR-065): normaliza el id y exige que exista y esté
    activo. Vacío → ""."""
    if not objetivo.strip():
        return ""
    id_ = _normalizar_id(objetivo)
    por_id = {r.id: r for r in _registros_en(proyecto, "OBJ")}
    reg = por_id.get(id_)
    if reg is None:
        raise ErrorMemoria(f"Invalid `objective`: {id_} does not exist; nothing was created.")
    if reg.estado != "active":
        raise ErrorMemoria(f"Invalid `objective`: {id_} is '{reg.estado}' (only active objectives can be linked); "
                           "nothing was created.")
    return id_


def _bloque_pendientes(proyecto: str) -> str:
    """Pendientes abiertos para get_context (ADR-026, ADR-061) agrupados por clase GTD en orden numérico de id dentro
    de cada grupo, omitiendo los grupos vacíos. OPEN.md sigue en disco con su formato."""
    abiertos = [r for r in _registros_en(proyecto, "P") if r.estado == "open"]
    lineas = [f"# Open items ({len(abiertos)})"]
    if not abiertos:
        return lineas[0]
    grupos: dict[str, list[Registro]] = {"actionable": [], "waiting": [], "incubated": [], "unclassified": []}
    for r in abiertos:
        clave = r.kind if r.kind in ("actionable", "waiting", "incubated") else "unclassified"
        grupos[clave].append(r)
    if grupos["actionable"]:
        lineas.append(f"## Actionable ({len(grupos['actionable'])})")
        for r in grupos["actionable"]:
            lineas.append(f"- {r.id} · {_titulo_acotado(r.titulo)} → {_titulo_acotado(r.next)}")
    if grupos["waiting"]:
        hoy = _registros._ahora().date()
        lineas.append(f"## Waiting ({len(grupos['waiting'])})")
        for r in grupos["waiting"]:
            marca = "⚠ " if _revision_vencida(r.review, hoy) else ""
            lineas.append(f"{marca}- {r.id} · {_titulo_acotado(r.titulo)} → {_titulo_acotado(r.next)}")
    if grupos["incubated"]:
        conteo: dict[str, int] = {}
        for r in grupos["incubated"]:
            version = r.next.strip()
            conteo[version] = conteo.get(version, 0) + 1
        partes = [f"{_titulo_acotado(v)}: {conteo[v]}" for v in sorted(v for v in conteo if v)]
        if conteo.get("", 0):
            partes.append(f"no version: {conteo['']}")
        lineas.append(f"## Incubated ({len(grupos['incubated'])})")
        lineas.append(" · ".join(partes))
    if grupos["unclassified"]:
        lineas.append(f"## Unclassified ({len(grupos['unclassified'])})")
        for r in grupos["unclassified"]:
            lineas.append(f"- {r.id} · {_titulo_acotado(r.titulo)} ({r.fecha})")
    lineas.append(f'Detail: read_document("{proyecto}", "P-NNN")')
    return "\n".join(lineas)


def _id_de_ruta(ruta: str) -> str | None:
    """Id que se pidió con una ruta que no existe: "T-24", "T-024.md", "tasks/T-024.md", ".project/tasks/T-024.md",
    ".project/decisions/ADR-020-<slug equivocado>.md". Solo si el resto de la ruta apunta a la memoria (nada, una
    carpeta de registros, .project o .project/<carpeta de registros>) y el prefijo es de un tipo conocido; así una
    ruta de código como "docs/T-001.md" o "src/T-1.java" nunca se resuelve a un registro."""
    partes = Path(ruta.strip()).parts
    if not partes:
        return None
    padre = partes[:-1]
    if padre and padre[0] == MEM:
        padre = padre[1:]
    if len(padre) > 1 or (padre and padre[0] not in CARPETAS):
        return None
    m = re.fullmatch(r"([A-Za-z]+-\d+)(-[^/]*)?(\.md)?", partes[-1])
    id_ = _normalizar_id(m.group(1)) if m else ""
    return id_ if id_.split("-")[0] in TIPOS else None


def _resolver_id(proyecto: str, ruta: str) -> Path | None:
    """Archivo real del registro al que se refiere `ruta` (que no existe), o None si `ruta` no tiene forma de id.
    Solo lee, y solo dentro de la carpeta de memoria. Id desconocido → ErrorMemoria con el último id de su tipo."""
    id_ = _id_de_ruta(ruta)
    if id_ is None:
        return None
    prefijo = id_.split("-")[0]
    mem = _mem(proyecto)
    carpeta = mem / TIPOS[prefijo][0]
    try:
        return _buscar_registro(carpeta, id_)
    except ErrorMemoria:
        existentes = _registros_de(mem, prefijo)
        if not existentes:
            raise ErrorMemoria(f"{id_} does not exist; there are no records in {MEM}/{TIPOS[prefijo][0]} yet.")
        raise ErrorMemoria(f"{id_} does not exist; the latest is {existentes[-1].id}.")


def _es_carpeta_de_registros(carpeta: str) -> str | None:
    """Prefijo si `carpeta` es .project/decisions|pending|tasks (con o sin "/" final)."""
    partes = Path(carpeta.strip()).parts
    return CARPETAS.get(partes[1]) if len(partes) == 2 and partes[0] == MEM else None


def _registros_en(proyecto: str, prefijo: str) -> list[Registro]:
    return _registros_de(_mem(proyecto), prefijo)


TOPE_TITULOS = 5   # coincidencias por título que buscar muestra (el id exacto no cuenta)


def _plano(texto: str) -> str:
    """Sin acentos ni mayúsculas, para comparar títulos: "Navegación" → "navegacion"."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).casefold()


def _coincidencias(proyecto: str, texto: str) -> tuple[list[Registro], int]:
    """Registros para buscar: primero el cuyo id es `texto` (en cualquier forma que acepte _normalizar_id), luego hasta
    TOPE_TITULOS cuyo título contiene `texto` al inicio de una palabra (sin distinguir mayúsculas ni acentos: "id" no
    coincide con "híbrido"; "asiento" sí con "Asientos"). Devuelve también cuántos títulos quedaron fuera del tope."""
    buscado = _plano(texto.strip())
    if not buscado:
        return [], 0
    objetivo = _normalizar_id(texto)
    patron = re.compile(rf"(?<!\w){re.escape(buscado)}")
    filas = _catalogo(proyecto)
    exactos = [r for r in filas if r.id == objetivo]
    titulos = [r for r in filas if r.id != objetivo and patron.search(_plano(r.titulo))]
    return exactos + titulos[:TOPE_TITULOS], max(len(titulos) - TOPE_TITULOS, 0)
