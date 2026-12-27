"""Read step of the task flow (ADR-064): one read of a memory holds its task files and their status history from git,
enough to compute any number of periods. Commits touching task files are traversed following renames, and `status` is
read from each revision's frontmatter without interpreting commit messages. Read-only; builds no report text."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

from ratifact.informe_memoria import _carpeta, _registro
from ratifact.registros import _normalizar_id
from ratifact.vocabulario import CLAVES_V1, ESTADOS, ESTADOS_V1

LEIDO = "read"
SIN_GIT = "no git repository"
FALLO_GIT = "git failed"
ESTADOS_VALIDOS = frozenset(ESTADOS["tarea"])
_ID_TAREA_RUTA = re.compile(r"^(?:tasks|tareas)/(T-\d+)(?:[-.].*)?\.md$")
_CERO_SHA = "0" * 40


class TareaLeida(NamedTuple):
    meta: dict                                          # current frontmatter (v2 keys and status)
    revisiones: list[tuple[dt.datetime, str]] | None    # (commit date, blob sha); None without a history
    estados: list[tuple[dt.datetime, str]]              # status changes; empty if no revision could be read


class LecturaFlujo(NamedTuple):
    estado: str                         # LEIDO, SIN_GIT or FALLO_GIT
    tareas: tuple[TareaLeida, ...]      # one per task file


def _parse_iso(texto: str) -> dt.datetime:
    return dt.datetime.fromisoformat(texto[:-1] + "+00:00" if texto.endswith("Z") else texto)


def _estado_de_bytes(datos: bytes) -> str | None:
    """Normalized English task status from raw Markdown bytes, or None if missing/unknown."""
    m = re.match(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", datos.decode("utf-8", errors="replace"), re.S)
    if not m:
        return None
    for linea in m.group(1).splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            if CLAVES_V1.get(clave.strip(), clave.strip()) == "status":
                v = valor.strip().lower()
                v = ESTADOS_V1["tarea"].get(v, v)
                return v if v in ESTADOS_VALIDOS else None
    return None


def _id_de_ruta(ruta: str) -> str | None:
    m = _ID_TAREA_RUTA.match(ruta)
    return _normalizar_id(m.group(1)) if m else None


def _aplicar_commit(historia: dict[str, list[tuple[dt.datetime, str]]], ts: dt.datetime,
                    cambios: list[tuple[str, str, str, str | None]]) -> None:
    """Apply one commit's raw diff entries (code, new_sha, path1, path2) to the path -> revisions map."""
    renombres, borrados, agregados, modificados = [], set(), [], []
    for codigo, sha, p1, p2 in cambios:
        if codigo.startswith("R") and p2 is not None:
            renombres.append((p1, p2, sha))
        elif codigo == "D":
            borrados.add(p1)
        elif codigo == "A":
            agregados.append((p1, sha))
        elif codigo.startswith("C") and p2 is not None:
            agregados.append((p2, sha))
        elif codigo in ("M", "T"):
            modificados.append((p1, sha))

    # Fallback rename pairing for tiny files rewritten during v1 -> v2 migration (D tareas/T-N + A tasks/T-N)
    borrados_por_id = {tid: p for p in borrados if (tid := _id_de_ruta(p))}
    nuevos = []
    for ruta, sha in agregados:
        tid = _id_de_ruta(ruta)
        anterior = borrados_por_id.pop(tid, None) if tid else None
        if anterior:
            borrados.discard(anterior)
            renombres.append((anterior, ruta, sha))
        else:
            nuevos.append((ruta, sha))

    previos = {viejo: historia.pop(viejo, []) for viejo, _, _ in renombres}
    for viejo, nuevo, sha in renombres:
        historia[nuevo] = previos[viejo] + ([(ts, sha)] if sha != _CERO_SHA else [])
    for viejo in borrados:
        historia.pop(viejo, None)
    for ruta, sha in nuevos:
        historia[ruta] = [(ts, sha)] if sha != _CERO_SHA else []
    for ruta, sha in modificados:
        if sha != _CERO_SHA:
            historia.setdefault(ruta, []).append((ts, sha))


def _historial_git(mem: Path) -> dict[str, list[tuple[dt.datetime, str]]] | None:
    """Chronological `(commit_dt, blob_sha)` revisions per live relative path, following renames (read-only)."""
    if not (mem / ".git").exists():
        return None
    r = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(mem), "log", "--first-parent", "--root", "--reverse",
         "--raw", "--no-abbrev", "-M", "-z", "--format=COMMIT%x09%H%x09%cI"], capture_output=True)
    if r.returncode != 0:
        return None
    tokens = r.stdout.split(b"\x00")
    historia: dict[str, list[tuple[dt.datetime, str]]] = {}
    ts_actual: dt.datetime | None = None
    cambios: list[tuple[str, str, str, str | None]] = []
    i, n = 0, len(tokens)
    while i < n:
        tok = tokens[i].lstrip(b"\n")
        if tok.startswith(b"COMMIT\t"):
            if ts_actual is not None and cambios:
                _aplicar_commit(historia, ts_actual, cambios)
            partes = tok.decode("utf-8", "replace").split("\t")
            ts_actual, cambios, i = (_parse_iso(partes[2]) if len(partes) >= 3 else None), [], i + 1
        elif tok.startswith(b":"):
            partes = tok.decode("utf-8", "replace").split()
            codigo, sha = partes[4], partes[3]
            if codigo.startswith(("R", "C")) and i + 2 < n:
                cambios.append((codigo, sha, tokens[i + 1].decode("utf-8", "replace"),
                                tokens[i + 2].decode("utf-8", "replace")))
                i += 3
            elif i + 1 < n:
                cambios.append((codigo, sha, tokens[i + 1].decode("utf-8", "replace"), None))
                i += 2
            else:
                i += 1
        else:
            i += 1
    if ts_actual is not None and cambios:
        _aplicar_commit(historia, ts_actual, cambios)
    return historia


def _leer_blobs(mem: Path, shas: set[str]) -> dict[str, bytes] | None:
    """Batch-read git blob contents with a single `git cat-file --batch` call; None if git fails."""
    if not shas:
        return {}
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(mem), "cat-file", "--batch"],
                       input=("\n".join(sorted(shas)) + "\n").encode("ascii"), capture_output=True)
    if r.returncode != 0:
        return None
    out, contenidos, pos, total = r.stdout, {}, 0, len(r.stdout)
    while pos < total:
        nl = out.index(b"\n", pos)
        enc = out[pos:nl].decode("ascii", "replace").split()
        pos = nl + 1
        if len(enc) >= 3 and enc[1] == "blob":
            tam = int(enc[2])
            contenidos[enc[0]] = out[pos:pos + tam]
            pos += tam + 1
    return contenidos


def _linea_estados(revisiones: list[tuple[dt.datetime, str]], blobs: dict[str, bytes]) -> list[tuple[dt.datetime, str]]:
    """Collapse consecutive identical normalized statuses, keeping the first timestamp of each run."""
    estados: list[tuple[dt.datetime, str]] = []
    for ts, sha in revisiones:
        estado = _estado_de_bytes(blobs[sha]) if sha in blobs else None
        if estado and (not estados or estados[-1][1] != estado):
            estados.append((ts, estado))
    return estados


def leer_flujo(mem: Path) -> LecturaFlujo:
    """Read a memory once: at most one `git log` and one `git cat-file`, none without task files. A failed
    `git cat-file` keeps the revisions, so it is still known in which period each task changed."""
    carpeta = _carpeta(mem, "tasks")
    archivos = sorted(carpeta.glob("T-*.md")) if carpeta.is_dir() else []
    metas = [_registro(a, "tarea")[0] for a in archivos]
    estado = LEIDO if (mem / ".git").exists() else SIN_GIT
    historia = _historial_git(mem) if archivos and estado == LEIDO else None
    if historia is None:
        if archivos and estado == LEIDO:
            estado = FALLO_GIT
        return LecturaFlujo(estado, tuple(TareaLeida(m, None, []) for m in metas))
    revisiones = [historia.get(a.relative_to(mem).as_posix(), []) for a in archivos]
    blobs = _leer_blobs(mem, {sha for revs in revisiones for _, sha in revs})
    if blobs is None:
        estado, blobs = FALLO_GIT, {}
    return LecturaFlujo(estado, tuple(TareaLeida(m, revs, _linea_estados(revs, blobs))
                                      for m, revs in zip(metas, revisiones)))
