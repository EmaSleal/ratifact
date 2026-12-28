"""Herramientas de pendientes (add_pending, classify_pending, close_pending) y bitácora de sesiones (log_session)."""
from __future__ import annotations

import datetime as _dt
import re

from ratifact import registros as _registros  # _ahora se busca en su módulo: las pruebas la reemplazan ahí
from ratifact.app import _ejecutar, herramienta
from ratifact.config import ErrorMemoria, _mem
from ratifact.esquema import _bloqueo
from ratifact.registros import (_buscar_registro, _commit, _duplicado_reciente, _escribir_atomico, _escribir_registro,
                                _hoy, _leer_registro, _mensaje_duplicado, _normalizar_id, _regenerar_vistas,
                                _siguiente_id, _slug)
from ratifact.vocabulario import DECISIONES, PENDIENTES, SESIONES

CLASES_PENDIENTE = ("actionable", "waiting", "incubated")
_PATRON_REVIEW = re.compile(r"(?:^|\s)review:\s*(\d+-\d+-\d+)$")


def _validar_clasificacion(kind: str, next_: str) -> tuple[str, str, str]:
    """Valida kind y next de un pendiente (actionable, waiting, incubated) y extrae review: YYYY-MM-DD en waiting."""
    clase = (kind or "").strip().lower()
    if clase not in CLASES_PENDIENTE:
        raise ErrorMemoria(f"Invalid `kind` {kind!r}: use {', '.join(CLASES_PENDIENTE)}.")
    siguiente = " ".join((next_ or "").split())
    if clase in ("actionable", "waiting") and not siguiente:
        raise ErrorMemoria(f"`next` is required when `kind` is '{clase}'.")
    review = ""
    if clase == "waiting":
        m = _PATRON_REVIEW.search(siguiente)
        if m:
            fecha = m.group(1)
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
                raise ErrorMemoria(f"Invalid review date '{fecha}': use a real calendar date in YYYY-MM-DD format.")
            try:
                _dt.date.fromisoformat(fecha)
            except ValueError:
                raise ErrorMemoria(
                    f"Invalid review date '{fecha}': use a real calendar date in YYYY-MM-DD format.") from None
            review = fecha
    return clase, siguiente, review


def _resumir(texto: str, limite: int = 200) -> str:
    """Resumen de una línea para el frontmatter: mide con los espacios ya unificados (como se guarda) y, si corta,
    termina en "…" dentro del límite."""
    unificado = " ".join(texto.split())
    return unificado if len(unificado) <= limite else unificado[:limite - 1] + "…"


@herramienta
def add_pending(project: str, topic: str, context: str, kind: str, next: str, owner: str = "") -> str:
    """Records an open question or unresolved topic with a required GTD classification (`kind` and `next`).
    Valid `kind` values and what goes in `next`:
    - `actionable`: concrete next action to take (non-empty).
    - `waiting`: what or whom we are waiting for (non-empty); optionally end with `review: YYYY-MM-DD` to store a
      review date and flag it when overdue.
    - `incubated`: target version (e.g. `1.1`), or empty string for no target version.
    Idempotent: if a pending item with this topic (ignoring case and spaces) was created in the last minutes AND is
    STILL 'open', nothing new is created and the existing id is returned. If that item was already closed, a human
    already intervened, so a new one is recorded."""
    proyecto, tema, contexto, dueno = project, topic, context, owner

    def f():
        clase, siguiente, review = _validar_clasificacion(kind, next)
        with _bloqueo(proyecto):
            carpeta = _mem(proyecto) / PENDIENTES
            carpeta.mkdir(parents=True, exist_ok=True)
            dup = _duplicado_reciente(carpeta, "P", "topic", tema, "open")
            if dup:
                return _mensaje_duplicado(dup["id"])
            id_ = _siguiente_id(carpeta, "P")
            ruta = carpeta / f"{id_}-{_slug(tema)}.md"
            meta = {"id": id_, "topic": tema, "status": "open", "date": _hoy(),
                    "created": _registros._ahora().isoformat(timespec="seconds"),
                    "kind": clase, "next": siguiente}
            if review:
                meta["review"] = review
            if dueno:
                meta["owner"] = dueno
            _escribir_registro(ruta, meta, contexto)
            sha = _commit(proyecto, [ruta, *_regenerar_vistas(proyecto)], f"{id_} {tema}")
            return f"{id_} recorded · commit {sha}"
    return _ejecutar(f)


@herramienta
def classify_pending(project: str, id: str, kind: str, next: str) -> str:
    """Reclassifies an open pending item, updating its `kind`, `next`, and optional `review` date and logging the
    previous classification in the body.
    Valid `kind` values and what goes in `next`:
    - `actionable`: concrete next action to take (non-empty).
    - `waiting`: what or whom we are waiting for (non-empty); optionally end with `review: YYYY-MM-DD` to store a
      review date (removed if the new classification has none).
    - `incubated`: target version (e.g. `1.1`), or empty string for no target version."""
    proyecto = project

    def f():
        clase, siguiente, review = _validar_clasificacion(kind, next)
        with _bloqueo(proyecto):
            ruta = _buscar_registro(_mem(proyecto) / PENDIENTES, id)
            meta, cuerpo = _leer_registro(ruta)
            if meta.get("status") != "open":
                desde = f" since {meta.get('closed', '?')}" if meta.get("status") == "closed" else ""
                raise ErrorMemoria(f"{meta['id']} is {meta.get('status', '?')}{desde}; nothing was changed.")
            prev_kind = meta.get("kind", "").strip()
            prev_next = meta.get("next", "").strip()
            if not prev_kind:
                anterior = "unclassified"
            elif prev_next:
                anterior = f"{prev_kind} — {prev_next}"
            else:
                anterior = f"{prev_kind} (no version)"
            nuevo = f"{clase} — {siguiente}" if siguiente else f"{clase} (no version)"
            meta["kind"] = clase
            meta["next"] = siguiente
            if review:
                meta["review"] = review
            else:
                meta.pop("review", None)
            _escribir_registro(ruta, meta, cuerpo + f"\n\n## Classification ({_hoy()})\nPrevious: {anterior}\n"
                               f"New: {nuevo}\n")
            sha = _commit(proyecto, [ruta, *_regenerar_vistas(proyecto)], f"{meta['id']} classified as {clase}")
            return f"{meta['id']} → {clase} · commit {sha}"
    return _ejecutar(f)


@herramienta
def close_pending(project: str, id: str, resolution: str, decision_id: str = "") -> str:
    """Closes a pending item (status 'closed'). If the resolution produced a decision, give its decision_id."""
    proyecto, resolucion, id_decision = project, resolution, decision_id

    def f():
        with _bloqueo(proyecto):
            ruta = _buscar_registro(_mem(proyecto) / PENDIENTES, id)
            meta, cuerpo = _leer_registro(ruta)
            if meta.get("status") == "closed":     # P-012: cerrar dos veces reescribía la resolución
                raise ErrorMemoria(f"{meta['id']} is already closed since {meta.get('closed', '?')}; nothing was "
                                   "changed.")
            decision = _normalizar_id(id_decision) if id_decision.strip() else ""
            if decision:
                try:
                    _buscar_registro(_mem(proyecto) / DECISIONES, decision)
                except ErrorMemoria:
                    raise ErrorMemoria(f"decision_id {decision} does not exist; nothing was changed.") from None
            meta.update(status="closed", closed=_hoy(), resolution=_resumir(resolucion))
            seccion = f"\n\n## Resolution ({_hoy()})\n{resolucion}\n"
            if decision:    # en su propio campo y línea: dentro del resumen, el corte podía perder el id
                meta["decision"] = decision
                seccion += f"\nDecision: {decision}\n"
            _escribir_registro(ruta, meta, cuerpo + seccion)
            sha = _commit(proyecto, [ruta, *_regenerar_vistas(proyecto)], f"{meta['id']} closed")
            nombrada = f" (decision {decision})" if decision else ""
            return f"{meta['id']} → closed{nombrada} · commit {sha}"
    return _ejecutar(f)


@herramienta
def log_session(project: str, summary: str) -> str:
    """End of a chat (close prompt): appends the session summary to sessions/YYYY-MM-DD.md."""
    proyecto, resumen = project, summary

    def f():
        with _bloqueo(proyecto):
            p = _mem(proyecto) / SESIONES / f"{_hoy()}.md"
            previo = p.read_text(encoding="utf-8") if p.exists() else f"# Sessions {_hoy()}\n"
            hora = _registros._ahora().strftime("%H:%M")
            _escribir_atomico(p, previo.rstrip("\n") + f"\n\n## {hora}\n{resumen.strip()}\n")
            return f"Session logged · commit {_commit(proyecto, [p], f'sesión {_hoy()} {hora}')}"
    return _ejecutar(f)
