"""Read step of the task flow (ADR-064): one read of a memory holds its task files and their status history from git,
enough to compute any number of periods. Commits touching task files are traversed following renames, and `status` is
read from each revision's frontmatter without interpreting commit messages. Also counts commits touching tasks or
decisions after the last commit touching INDEX.md (in history order). Read-only; builds no report text."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from pathlib import Path
from typing import Callable, NamedTuple

from ratifact.informe_memoria import _carpeta, _registro
from ratifact.registros import _normalizar_id
from ratifact.vocabulario import CLAVES_V1, ESTADOS, ESTADOS_V1

LEIDO, SIN_GIT, SIN_COMMITS = "read", "no git repository", "repository has no commits"
SIN_PROGRAMA_GIT, FALLO_GIT = "git is not available", "git failed"
FALLO_LOG, FALLO_CAT_FILE, SALIDA_INVALIDA = "git log failed", "git cat-file failed", "unparseable git output"
ESTADOS_VALIDOS = frozenset(ESTADOS["tarea"])
_ID_TAREA_RUTA = re.compile(r"^(?:tasks|tareas)/(T-\d+)(?:[-.].*)?\.md$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_CERO_SHA = "0" * 40
_CODIGOS_RAW = frozenset("AMDRTCUXB")


class ErrorHistorial(Exception):
    """Specific reason why a memory's git history could not be read."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class HistorialGit(dict):
    """Live relative path -> chronological `(commit_dt, blob_sha)` revisions, plus commits after last INDEX.md."""

    def __init__(self, *args, commits_desde_index: int | None = None, head: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self.commits_desde_index = commits_desde_index
        self.head = head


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
                v = ESTADOS_V1["tarea"].get(valor.strip().lower(), valor.strip().lower())
                return v if v in ESTADOS_VALIDOS else None
    return None


def _id_de_ruta(ruta: str) -> str | None:
    m = _ID_TAREA_RUTA.match(ruta)
    return _normalizar_id(m.group(1)) if m else None


def es_ruta_tarea(ruta: str) -> bool:
    """True if `ruta` is a task file path inside `tasks/` or v1 `tareas/`."""
    return ruta.startswith(("tasks/T-", "tareas/T-")) and ruta.endswith(".md") and ruta.count("/") == 1


def _es_tarea_o_decision(ruta: str) -> bool:
    return ruta.startswith(("tasks/", "tareas/", "decisions/", "decisiones/"))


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


def _contar_index(cambios: list[tuple[str, str, str, str | None]], index_visto: bool,
                  desde_index: int) -> tuple[bool, int]:
    """Update (index_seen, task/decision commits after last INDEX.md) for one commit in history order."""
    rutas = [p for _, _, p1, p2 in cambios for p in ((p1, p2) if p2 is not None else (p1,))]
    if "INDEX.md" in rutas:
        return True, 0
    return (True, desde_index + 1) if index_visto and any(_es_tarea_o_decision(r) for r in rutas) else (index_visto, desde_index)


def _parsear_commit(tok: bytes) -> tuple[str, dt.datetime]:
    partes = tok.decode("utf-8", "replace").split("\t")
    if len(partes) != 3 or not _SHA_RE.fullmatch(partes[1]):
        raise ErrorHistorial(SALIDA_INVALIDA)
    try:
        ts = _parse_iso(partes[2])
    except ValueError as e:
        raise ErrorHistorial(SALIDA_INVALIDA) from e
    if ts.tzinfo is None:
        raise ErrorHistorial(SALIDA_INVALIDA)
    return partes[1], ts


def _parsear_cambio(tok: bytes, tokens: list[bytes], i: int) -> tuple[tuple[str, str, str, str | None], int]:
    partes = tok.decode("utf-8", "replace").split()
    if len(partes) != 5 or not _SHA_RE.fullmatch(partes[3]) or not partes[4] or partes[4][0] not in _CODIGOS_RAW:
        raise ErrorHistorial(SALIDA_INVALIDA)
    codigo, sha = partes[4], partes[3]
    if codigo.startswith(("R", "C")):
        if i + 2 >= len(tokens) or not tokens[i + 1] or not tokens[i + 2]:
            raise ErrorHistorial(SALIDA_INVALIDA)
        return (codigo, sha, tokens[i + 1].decode("utf-8", "replace"), tokens[i + 2].decode("utf-8", "replace")), i + 3
    if i + 1 >= len(tokens) or not tokens[i + 1]:
        raise ErrorHistorial(SALIDA_INVALIDA)
    return (codigo, sha, tokens[i + 1].decode("utf-8", "replace"), None), i + 2


def _parsear_log(salida: bytes) -> HistorialGit:
    """Strictly parse `git log --raw -z --format=COMMIT%x09%H%x09%cI` into revisions and INDEX commit count."""
    tokens = salida.split(b"\x00")
    historia: dict[str, list[tuple[dt.datetime, str]]] = {}
    ts_actual: dt.datetime | None = None
    cambios: list[tuple[str, str, str, str | None]] = []
    commits, index_visto, desde_index, ultimo_sha, i, n = 0, False, 0, "", 0, len(tokens)
    while i < n:
        tok = tokens[i].lstrip(b"\n")
        if not tok and i == n - 1:
            break
        if tok.startswith(b"COMMIT\t"):
            if ts_actual is not None and cambios:
                _aplicar_commit(historia, ts_actual, cambios)
                index_visto, desde_index = _contar_index(cambios, index_visto, desde_index)
            ultimo_sha, ts_actual = _parsear_commit(tok)
            cambios, commits, i = [], commits + 1, i + 1
        elif tok.startswith(b":") and ts_actual is not None:
            cambio, i = _parsear_cambio(tok, tokens, i)
            cambios.append(cambio)
        else:
            raise ErrorHistorial(SALIDA_INVALIDA)
    if commits == 0:
        raise ErrorHistorial(SALIDA_INVALIDA)
    if ts_actual is not None and cambios:
        _aplicar_commit(historia, ts_actual, cambios)
        index_visto, desde_index = _contar_index(cambios, index_visto, desde_index)
    return HistorialGit(historia, commits_desde_index=desde_index if index_visto else None, head=ultimo_sha)


def _correr_git(mem: Path, args: list[str], *, entrada: bytes | None = None,
                error_os: str = FALLO_GIT) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(mem), *args], input=entrada, capture_output=True)
    except FileNotFoundError as e:
        raise ErrorHistorial(SIN_PROGRAMA_GIT) from e
    except OSError as e:
        raise ErrorHistorial(error_os) from e


def cabeza_git(mem: Path) -> str:
    """Current HEAD commit SHA of `mem`, or raises ErrorHistorial (no git, no commits, git missing/failed/invalid)."""
    if not (mem / ".git").exists():
        raise ErrorHistorial(SIN_GIT)
    r = _correr_git(mem, ["rev-parse", "--verify", "-q", "HEAD"])
    if r.returncode == 0:
        sha = r.stdout.decode("ascii", "replace").strip()
        if not _SHA_RE.fullmatch(sha):
            raise ErrorHistorial(SALIDA_INVALIDA)
        return sha
    if r.returncode == 1 and not r.stderr:
        sym = _correr_git(mem, ["symbolic-ref", "-q", "HEAD"])
        if sym.returncode == 0 and sym.stdout.strip():
            raise ErrorHistorial(SIN_COMMITS)
    raise ErrorHistorial(FALLO_GIT)


def _historial_git(mem: Path) -> HistorialGit | None:
    """Chronological `(commit_dt, blob_sha)` revisions per live relative path, following renames (read-only)."""
    if not (mem / ".git").exists():
        return None
    r = _correr_git(mem, ["log", "--first-parent", "--root", "--reverse", "--raw", "--no-abbrev", "-M", "-z",
                          "--format=COMMIT%x09%H%x09%cI"], error_os=FALLO_LOG)
    if r.returncode != 0:
        raise ErrorHistorial(SIN_COMMITS if b"does not have any commits yet" in r.stderr else FALLO_LOG)
    return _parsear_log(r.stdout)


def _leer_blobs(mem: Path, shas: set[str], *, estricto: bool = True) -> dict[str, bytes]:
    """Batch-read git blob contents with a single `git cat-file --batch` call; raises ErrorHistorial on failure."""
    if not shas:
        return {}
    r = _correr_git(mem, ["cat-file", "--batch"], entrada=("\n".join(sorted(shas)) + "\n").encode("ascii"),
                    error_os=FALLO_CAT_FILE)
    if r.returncode != 0:
        raise ErrorHistorial(FALLO_CAT_FILE)
    out, contenidos, pos, total = r.stdout, {}, 0, len(r.stdout)
    while pos < total:
        nl = out.find(b"\n", pos)
        if nl == -1:
            raise ErrorHistorial(SALIDA_INVALIDA)
        enc, pos = out[pos:nl].decode("ascii", "replace").split(), nl + 1
        if len(enc) == 2 and enc[1] == "missing":
            if estricto:
                raise ErrorHistorial(FALLO_CAT_FILE)
            continue
        if len(enc) != 3 or enc[1] != "blob" or not enc[2].isdigit():
            raise ErrorHistorial(SALIDA_INVALIDA)
        tam = int(enc[2])
        if pos + tam >= total or out[pos + tam:pos + tam + 1] != b"\n":
            raise ErrorHistorial(SALIDA_INVALIDA)
        contenidos[enc[0]], pos = out[pos:pos + tam], pos + tam + 1
    if estricto and not shas.issubset(contenidos):
        raise ErrorHistorial(FALLO_CAT_FILE)
    return contenidos


def _linea_estados(revisiones: list[tuple[dt.datetime, str]], blobs: dict[str, bytes]) -> list[tuple[dt.datetime, str]]:
    """Collapse consecutive identical normalized statuses, keeping the first timestamp of each run."""
    estados: list[tuple[dt.datetime, str]] = []
    for ts, sha in revisiones:
        estado = _estado_de_bytes(blobs[sha]) if sha in blobs else None
        if estado and (not estados or estados[-1][1] != estado):
            estados.append((ts, estado))
    return estados


def tareas_en_disco(mem: Path, filtro: Callable[[Path], bool] | None = None) -> list[tuple[str, dict]]:
    """Current task files in `mem` as `(relative_posix_path, normalized_meta)`."""
    carpeta = _carpeta(mem, "tasks")
    archivos = sorted(carpeta.glob("T-*.md")) if carpeta.is_dir() else []
    if filtro is not None:
        archivos = [a for a in archivos if filtro(a)]
    return [(a.relative_to(mem).as_posix(), _registro(a, "tarea")[0]) for a in archivos]


def leer_flujo(mem: Path) -> LecturaFlujo:
    """Read a memory once: at most one `git log` and one `git cat-file`, none without task files. A failed
    `git cat-file` keeps the revisions, so it is still known in which period each task changed."""
    actuales = tareas_en_disco(mem)
    estado = LEIDO if (mem / ".git").exists() else SIN_GIT
    if not actuales or estado != LEIDO:
        return LecturaFlujo(estado, tuple(TareaLeida(m, None, []) for _, m in actuales))
    try:
        historia = _historial_git(mem)
    except ErrorHistorial:
        historia = None
    if historia is None:
        return LecturaFlujo(FALLO_GIT, tuple(TareaLeida(m, None, []) for _, m in actuales))
    revisiones = [historia.get(rel, []) for rel, _ in actuales]
    try:
        blobs = _leer_blobs(mem, {sha for revs in revisiones for _, sha in revs}, estricto=False)
    except ErrorHistorial:
        estado, blobs = FALLO_GIT, {}
    return LecturaFlujo(estado, tuple(TareaLeida(m, revs, _linea_estados(revs, blobs))
                                      for (_, m), revs in zip(actuales, revisiones)))
