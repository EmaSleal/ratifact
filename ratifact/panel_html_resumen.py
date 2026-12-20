"""HTML of the sections of the `ratifact web` home page that answer "what can I do now?" (next actions, active
objectives, projects) and of the `/tasks` page. Same rules as `panel_html`: every text is escaped and the only
links are internal paths."""
from __future__ import annotations

from urllib.parse import quote

from ratifact.panel_html_base import _VOLVER, _e, _pagina, _tabla, enlace, url_proyecto, url_registro
from ratifact.panel_resumen import Resumen
from ratifact.panel_tareas import OTROS, VistaTareas


def url_tareas(proyecto: str = "") -> str:
    return "/tasks" + (f"?project={quote(proyecto, safe='')}" if proyecto else "")


def _proyecto(nombre: str) -> str:
    return enlace(url_proyecto(nombre), nombre)


def _objetivo(o) -> str:
    n = o.abiertas + o.merged + o.descartadas
    return "no linked tasks" if not n else f"{o.abiertas} open, {o.merged} merged, {o.descartadas} discarded"


def secciones(r: Resumen) -> str:
    """Next actions, active objectives and projects, in that order."""
    filas = []
    for p in r.acciones:
        filas.extend((_proyecto(p.proyecto), enlace(url_registro(p.proyecto, a.id), a.id), _e(a.titulo),
                      _e(a.siguiente)) for a in p.filas)
        if p.total > len(p.filas):
            fuera = p.total - len(p.filas)
            filas.append((_proyecto(p.proyecto), "", enlace(url_proyecto(p.proyecto), f"{fuera} more"), ""))
    # the group total counts every item, also those beyond the per-project limit
    acciones = _tabla("Next actions", "No open actionable items.", ("Project", "Id", "Title", "Next step"), filas,
                      r.total_acciones)
    objetivos = _tabla("Active objectives", "No active objectives.",
                       ("Project", "Id", "Title", "Metric", "Linked tasks"),
                       [(_proyecto(o.proyecto), enlace(url_registro(o.proyecto, o.id), o.id), _e(o.titulo),
                         _e(o.metrica), _e(_objetivo(o))) for o in r.objetivos])
    proyectos = _tabla("Projects", "No projects registered.", ("Project", "Last change", "What changed"),
                       [(_proyecto(a.proyecto), _e(a.fecha), _e(a.asunto)) for a in r.actividad])
    def tarjeta(html: str, clase: str = "tarjeta") -> str:
        return f"<section class=\"{clase}\">\n{html}</section>\n"
    return tarjeta(acciones, "tarjeta ancha") + tarjeta(objetivos) + tarjeta(proyectos)


def tareas(v: VistaTareas, barra: str = "") -> str:
    """The `/tasks` page: open tasks grouped by status, with a link per project that has open tasks."""
    partes = [_VOLVER + "</p>\n", "<h1>Open tasks</h1>\n",
              "<p class=\"sub\">Read-only. Since when each task is in its status comes from the memory history.</p>\n"]
    if v.error_config:
        partes.append(f"<p class=\"avisos\">{_e(v.error_config)}</p>\n")
        return _pagina("ratifact: tasks", "".join(partes), barra)
    enlaces = [enlace(url_tareas(), "All projects") if v.filtro else "<strong>All projects</strong>"]
    enlaces.extend(f"<strong>{_e(p)}</strong>" if p == v.filtro else enlace(url_tareas(p), p) for p in v.proyectos)
    partes.append("<p class=\"nav\">Project: " + " &middot; ".join(enlaces) + "</p>\n")
    if v.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Projects not read ({len(v.avisos)})</h2>\n<ul>\n")
        partes.extend(f"<li><strong>{_proyecto(a.proyecto)}</strong>: {_e(a.motivo)}</li>\n" for a in v.avisos)
        partes.append("</ul>\n</div>\n")
    for estado, filas in v.grupos:
        otro = estado == OTROS
        cabeceras = ("Project", "Id", "Title", "Status", "In this status since") if otro else (
            "Project", "Id", "Title", "In this status since")
        celdas = [(_proyecto(f.proyecto), enlace(url_registro(f.proyecto, f.id), f.id), _e(f.titulo),
                   *((_e(f.estado or "(none)"),) if otro else ()), _e(f.desde)) for f in filas]
        partes.append(_tabla("Other statuses" if otro else estado, "No tasks.", cabeceras, celdas))
    return _pagina("ratifact: tasks", "".join(partes), barra)
