"""Herramientas de objetivos de proyecto (ADR-065, Hoshin Kanri): add_objective y close_objective."""
from __future__ import annotations

from ratifact import registros as _registros  # _ahora se busca en su módulo: las pruebas la reemplazan ahí
from ratifact.app import _ejecutar, herramienta
from ratifact.catalogo import _registros_de
from ratifact.config import ErrorMemoria, _mem
from ratifact.esquema import _bloqueo
from ratifact.registros import (_buscar_registro, _commit, _duplicado_reciente, _escribir_registro, _hoy,
                                _leer_registro, _mensaje_duplicado, _regenerar_vistas, _siguiente_id, _slug)
from ratifact.vocabulario import OBJETIVOS

MAX_OBJETIVOS_ACTIVOS = 5
ESTADOS_CIERRE_OBJETIVO = ("achieved", "dropped")


def _cita_markdown(cita: str) -> str:
    return "\n".join(f"> {linea}" if linea else ">" for linea in cita.splitlines())


@herramienta
def add_objective(project: str, title: str, metric: str, context: str, user_quote: str) -> str:
    """Records a measurable project objective in .project/objectives/ (status 'active').
    Call this ONLY when the user explicitly asks to set an objective, with the user's literal words in `user_quote`
    — never on the agent's own initiative.
    `metric`: concrete, verifiable measure of success (non-empty, e.g. a target threshold, count, or observable
    outcome). `title`, `metric`, and `user_quote` are all required and non-empty.
    At most 5 objectives can be active at the same time; trying to add a 6th fails and lists the 5 active ones (closed
    objectives do not count).
    Idempotent: if an objective with this title (ignoring case and spaces) was created in the last minutes AND is
    STILL 'active', nothing new is created and the existing id is returned."""
    proyecto = project

    def f():
        titulo = " ".join((title or "").split())
        metrica = " ".join((metric or "").split())
        cita = (user_quote or "").strip()
        contexto = (context or "").strip()
        if not titulo:
            raise ErrorMemoria("Missing `title`: an objective requires a non-empty title.")
        if not metrica:
            raise ErrorMemoria("Missing `metric`: an objective requires a non-empty measurable metric.")
        if not cita:
            raise ErrorMemoria("Missing `user_quote`: the user's literal words setting the objective.")
        with _bloqueo(proyecto):
            mem = _mem(proyecto)
            carpeta = mem / OBJETIVOS
            dup = _duplicado_reciente(carpeta, "OBJ", "title", titulo, "active")
            if dup:
                return _mensaje_duplicado(dup["id"])
            activos = [r for r in _registros_de(mem, "OBJ") if r.estado == "active"]
            if len(activos) >= MAX_OBJETIVOS_ACTIVOS:
                lista = "\n".join(f"- {r.id} · {r.titulo}" for r in activos)
                raise ErrorMemoria(
                    f"Maximum of {MAX_OBJETIVOS_ACTIVOS} active objectives reached; close one with "
                    f"close_objective first:\n{lista}"
                )
            carpeta.mkdir(parents=True, exist_ok=True)
            id_ = _siguiente_id(carpeta, "OBJ")
            ruta = carpeta / f"{id_}-{_slug(titulo)}.md"
            meta = {"id": id_, "title": titulo, "metric": metrica, "status": "active", "date": _hoy(),
                    "created": _registros._ahora().isoformat(timespec="seconds")}
            partes = [f"# {id_} — {titulo}"]
            if contexto:
                partes += ["## Context", contexto]
            partes += ["## User quote", _cita_markdown(cita)]
            _escribir_registro(ruta, meta, "\n\n".join(partes))
            sha = _commit(proyecto, [ruta, *_regenerar_vistas(proyecto)], f"{id_} {titulo}")
            return f"{id_} recorded · commit {sha}"
    return _ejecutar(f)


@herramienta
def close_objective(project: str, id: str, status: str, resolution: str) -> str:
    """Closes an active project objective. `status`: 'achieved' or 'dropped'. `resolution`: non-empty explanation of
    the outcome or why it was dropped (stored in the record body). Closed objectives cannot be reopened."""
    proyecto = project

    def f():
        estado = (status or "").strip().lower()
        if estado not in ESTADOS_CIERRE_OBJETIVO:
            raise ErrorMemoria(f"Invalid status '{status}'. Use: {', '.join(ESTADOS_CIERRE_OBJETIVO)}.")
        resolucion = (resolution or "").strip()
        if not resolucion:
            raise ErrorMemoria("Missing `resolution`: explain how the objective was achieved or why it was dropped.")
        with _bloqueo(proyecto):
            ruta = _buscar_registro(_mem(proyecto) / OBJETIVOS, id)
            meta, cuerpo = _leer_registro(ruta)
            if meta.get("status") != "active":
                desde = f" since {meta.get('closed', '?')}" if meta.get("closed") else ""
                raise ErrorMemoria(
                    f"{meta['id']} is already {meta.get('status', '?')}{desde}; nothing was changed."
                )
            meta["status"] = estado
            meta["closed"] = _hoy()
            cuerpo = cuerpo.rstrip() + f"\n\n## Resolution ({_hoy()})\n{resolucion}\n"
            _escribir_registro(ruta, meta, cuerpo)
            sha = _commit(proyecto, [ruta, *_regenerar_vistas(proyecto)], f"{meta['id']} → {estado}")
            return f"{meta['id']} → {estado} · commit {sha}"
    return _ejecutar(f)
