"""In-memory git history cache for `ratifact web`: keeps each memory's parsed task status history and INDEX
commit count in the server process, keyed by its resolved path and validated by HEAD commit SHA. Re-reads only when
HEAD changes (new commit, amend, reset); failed reads are never cached; nothing is ever written to disk. Thread-safe
and shared across `/`, `/tasks` and `/flow`."""
from __future__ import annotations

import datetime as dt
import threading
from pathlib import Path
from typing import NamedTuple

from ratifact import flujo_historial
from ratifact.flujo_historial import FALLO_CAT_FILE, FALLO_GIT, LEIDO, SIN_GIT, SIN_PROGRAMA_GIT, ErrorHistorial

_LOCK_MAPA = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}
_CACHE: dict[str, HistorialMemoria] = {}


class HistorialMemoria(NamedTuple):
    head: str
    revisiones: dict[str, tuple[tuple[dt.datetime, str], ...]]
    estados: dict[str, tuple[tuple[dt.datetime, str], ...]]
    commits_desde_index: int | None


class ResultadoHistorial(NamedTuple):
    estado: str                             # LEIDO or the specific error reason
    historial: HistorialMemoria | None      # None when reading failed


def _clave(mem: Path) -> str:
    try:
        return str(mem.resolve())
    except OSError:
        return str(mem)


def _lock_de(clave: str) -> threading.Lock:
    with _LOCK_MAPA:
        return _LOCKS.setdefault(clave, threading.Lock())


def _cargar(mem: Path, head: str) -> HistorialMemoria | None:
    historia = flujo_historial._historial_git(mem)
    if historia is None:
        return None
    revs = {ruta: tuple(lista) for ruta, lista in historia.items() if flujo_historial.es_ruta_tarea(ruta)}
    shas = {sha for lista in revs.values() for _, sha in lista}
    blobs = flujo_historial._leer_blobs(mem, shas)
    if blobs is None:
        raise ErrorHistorial(FALLO_CAT_FILE)
    estados = {ruta: tuple(flujo_historial._linea_estados(list(lista), blobs)) for ruta, lista in revs.items()}
    return HistorialMemoria(getattr(historia, "head", "") or head, revs, estados,
                            getattr(historia, "commits_desde_index", None))


def leer_historial(mem: Path) -> ResultadoHistorial:
    """Return the cached history of `mem` when HEAD matches, otherwise read it from git and cache only on success."""
    clave = _clave(mem)
    with _lock_de(clave):
        try:
            head = flujo_historial.cabeza_git(mem)
        except ErrorHistorial as e:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(e.motivo, None)
        except FileNotFoundError:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(SIN_PROGRAMA_GIT, None)
        except Exception:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(FALLO_GIT, None)

        guardado = _CACHE.get(clave)
        if guardado is not None and guardado.head == head:
            return ResultadoHistorial(LEIDO, guardado)

        try:
            nuevo = _cargar(mem, head)
        except ErrorHistorial as e:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(e.motivo, None)
        except FileNotFoundError:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(SIN_PROGRAMA_GIT, None)
        except Exception:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(FALLO_GIT, None)

        if nuevo is None:
            _CACHE.pop(clave, None)
            return ResultadoHistorial(SIN_GIT, None)
        _CACHE[clave] = nuevo
        return ResultadoHistorial(LEIDO, nuevo)


def limpiar_cache() -> None:
    """Clear the process cache (for tests)."""
    with _LOCK_MAPA:
        _CACHE.clear()
        _LOCKS.clear()
