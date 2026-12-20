"""Task flow section of `ratifact report` (Theory of Constraints, ADR-064): time spent per status, rework rate and
current WIP computed read-only from each memory's git history. Traverses commits touching task files (following
renames) and reads `status` from each revision's frontmatter without interpreting commit messages. Never modifies any
memory or `get_context`."""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import subprocess
from collections import Counter
from pathlib import Path

from ratifact.informe_memoria import _carpeta, _memoria, _porcentaje, _registro, ruta_config
from ratifact.plurales import contar
from ratifact.registros import _normalizar_id
from ratifact.vocabulario import CLAVES_V1, ESTADOS, ESTADOS_V1

ESTADOS_FLUJO = ("todo", "in_progress", "in_review", "changes_requested")
ESTADOS_COLA = ("todo", "in_review", "changes_requested")  # only these compete for the mark; in_progress is execution
ESTADOS_VALIDOS = frozenset(ESTADOS["tarea"])
NOTA = ('Note: "longest wait" compares only queue statuses (todo, in_review, changes_requested); in_progress is '
        'execution, not wait. It is informative, not a verdict — the longest queue usually forms in front of the '
        'constraint.')
_ID_TAREA_RUTA = re.compile(r"^(?:tasks|tareas)/(T-\d+)(?:[-.].*)?\.md$")
_CERO_SHA = "0" * 40


def _ahora() -> dt.datetime:
    """Current UTC time; monkeypatched in tests for deterministic ongoing durations."""
    return dt.datetime.now(dt.timezone.utc)


def _con_tz(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.astimezone()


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


def _leer_blobs(mem: Path, shas: set[str]) -> dict[str, bytes]:
    """Batch-read git blob contents with a single `git cat-file --batch` call."""
    if not shas:
        return {}
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(mem), "cat-file", "--batch"],
                       input=("\n".join(sorted(shas)) + "\n").encode("ascii"), capture_output=True)
    if r.returncode != 0:
        return {}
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


def _medir_tarea(estados: list[tuple[dt.datetime, str]],
                 ahora: dt.datetime) -> tuple[dict[str, float], str | None, bool]:
    """Sum stay durations (in hours) per active status for a task with >= 1 status transition."""
    horas: dict[str, float] = {}
    for (ts_ini, estado), (ts_fin, _) in zip(estados, estados[1:]):
        if estado in ESTADOS_FLUJO:
            horas[estado] = horas.get(estado, 0.0) + max(0.0, (ts_fin - ts_ini).total_seconds() / 3600)
    ts_ult, estado_ult = estados[-1]
    en_curso = estado_ult if estado_ult in ESTADOS_FLUJO else None
    if en_curso is not None:
        horas[en_curso] = horas.get(en_curso, 0.0) + max(0.0, (ahora - ts_ult).total_seconds() / 3600)
    return horas, en_curso, any(e == "changes_requested" for _, e in estados)


def _formatear_estado(estado: str, valores: list[float], en_curso: int, es_mayor: bool) -> str:
    if not valores:
        return f"    {estado:<19}— · 0 tasks"
    med, prom = statistics.median(valores), sum(valores) / len(valores)
    escala, unidad = (24.0, "d") if med > 48.0 else (1.0, "h")
    cuenta = contar(len(valores), "task") + (f" ({en_curso} ongoing)" if en_curso else "")
    marca = "  ← longest wait" if es_mayor else ""
    return f"    {estado:<19}median {med / escala:.1f} {unidad} · mean {prom / escala:.1f} {unidad} · {cuenta}{marca}"


def _fecha_en_periodo(meta: dict, desde: dt.datetime) -> bool:
    for clave in ("updated", "created", "date"):
        valor = str(meta.get(clave) or "")[:10]
        if valor:
            try:
                return dt.date.fromisoformat(valor) >= desde.date()
            except ValueError:
                continue
    return True


def _proyecto(nombre: str, mem: Path, desde: dt.datetime, ahora: dt.datetime) -> list[str]:
    carpeta = _carpeta(mem, "tasks")
    archivos = sorted(carpeta.glob("T-*.md")) if carpeta.is_dir() else []
    if not archivos:
        return []
    metas = {a: _registro(a, "tarea")[0] for a in archivos}
    wip = Counter(m.get("status", "") for m in metas.values() if m.get("status", "") in ESTADOS_FLUJO)
    duraciones: dict[str, list[float]] = {e: [] for e in ESTADOS_FLUJO}
    en_curso_por: Counter[str] = Counter()
    medidas = retrabajo = sin_datos = 0

    historia = _historial_git(mem)
    if historia is None:
        sin_datos = len(archivos)
    else:
        rels = {a: a.relative_to(mem).as_posix() for a in archivos}
        blobs = _leer_blobs(mem, {sha for r in rels.values() for _, sha in historia.get(r, ())})
        for archivo in archivos:
            revs = historia.get(rels[archivo], [])
            if not revs:
                sin_datos += _fecha_en_periodo(metas[archivo], desde)
                continue
            estados = _linea_estados(revs, blobs)
            if not estados:
                sin_datos += any(t >= desde for t, _ in revs)
                continue
            if not any(t >= desde for t, _ in estados):
                continue
            if len(estados) < 2:
                sin_datos += 1
                continue
            horas, en_curso, tuvo_retrabajo = _medir_tarea(estados, ahora)
            medidas, retrabajo = medidas + 1, retrabajo + tuvo_retrabajo
            for e, h in horas.items():
                duraciones[e].append(h)
            if en_curso:
                en_curso_por[en_curso] += 1

    if not medidas and not sin_datos and not sum(wip.values()):
        return []
    medianas = {e: statistics.median(duraciones[e]) for e in ESTADOS_FLUJO if duraciones[e]}
    cola = {e: m for e, m in medianas.items() if e in ESTADOS_COLA}
    mayor = max(cola, key=cola.__getitem__) if cola and max(cola.values()) > 0 else None
    lineas = [f"  {nombre}: {contar(medidas, 'measured task')} · no data: {sin_datos}",
              *(_formatear_estado(e, duraciones[e], en_curso_por[e], e == mayor) for e in ESTADOS_FLUJO),
              f"    rework: {f'{retrabajo} of {medidas}, {_porcentaje(retrabajo, medidas)}' if medidas else '—'}",
              "    WIP: " + " · ".join(f"{e} {wip[e]}" for e in ESTADOS_FLUJO)]
    return lineas


def seccion(desde: dt.datetime, proyecto: str | None, *, ahora: dt.datetime | None = None) -> list[str]:
    """Lines of the Task flow section (without its title). `desde` may be naive local time or tz-aware."""
    config = ruta_config()
    try:
        proyectos = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"- no configuration ({config})"]
    desde_tz, ahora_tz = _con_tz(desde), (_con_tz(ahora) if ahora is not None else _ahora())
    lineas: list[str] = []
    for nombre, p in proyectos.items():
        if proyecto and nombre != proyecto or not isinstance(p, dict):
            continue
        lineas += _proyecto(nombre, _memoria(nombre, p), desde_tz, ahora_tz)
    return (lineas + [f"  {NOTA}"]) if lineas else ["  no tasks in the period"]
