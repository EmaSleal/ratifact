"""HTML of the `ratifact web` home page: search, warnings, four totals and the sections as cards (the three inbox
groups, then next actions across the full width, then objectives and projects). Same rules as `panel_html`: every
text is escaped and the only links are internal paths."""
from __future__ import annotations

import datetime as _dt

from ratifact import registros
from ratifact.panel_datos import Bandeja, Fila
from ratifact.panel_html_base import _e, _form_busqueda, _pagina, enlace, url_proyecto, url_registro
from ratifact.panel_html_resumen import secciones
from ratifact.panel_resumen import Resumen
from ratifact.plurales import contar

# (title of the group, header of its date column, text when empty)
GRUPOS = (("Proposed decisions", "Date", "No proposed decisions."),
          ("Tasks in review", "Waiting since", "No tasks in review."),
          ("Waiting items past their review date", "Review", "No waiting items past their review date."))


def _fecha(f: Fila, hoy: _dt.date | None, vencida: bool) -> str:
    """Date cell; an overdue review also says in words how many days it is overdue."""
    if not vencida or hoy is None:
        return _e(f.fecha)
    try:
        dias = (hoy - _dt.date.fromisoformat(f.fecha.strip())).days
    except ValueError:
        return _e(f.fecha)
    return f"{_e(f.fecha)} &middot; <span class=\"vencido\">{contar(dias, 'day')} overdue</span>"


def _grupo(titulo: str, columna_fecha: str, texto_vacio: str, filas: list[Fila], hoy: _dt.date | None = None,
           vencidas: bool = False) -> str:
    partes = ["<section class=\"tarjeta\">\n", f"<h2>{_e(titulo)} ({len(filas)})</h2>\n"]
    if not filas:
        partes.append(f"<p class=\"vacio\">{_e(texto_vacio)}</p>\n</section>\n")
        return "".join(partes)
    partes.append(f"<table>\n<tr><th>Project</th><th>Id</th><th>Title</th><th>{_e(columna_fecha)}</th></tr>\n")
    for f in filas:
        partes.append(f"<tr><td>{enlace(url_proyecto(f.proyecto), f.proyecto)}</td>"
                      f"<td class=\"id\">{enlace(url_registro(f.proyecto, f.id), f.id)}</td><td>{_e(f.titulo)}</td>"
                      f"<td class=\"fecha\">{_fecha(f, hoy, vencidas)}</td></tr>\n")
    partes.append("</table>\n</section>\n")
    return "".join(partes)


def _totales(b: Bandeja, r: Resumen | None) -> str:
    """Four totals: proposed decisions, tasks in review (orange), overdue reviews (red) and next actions."""
    datos = [("Proposed decisions", len(b.decisiones), ""), ("Tasks in review", len(b.tareas), "naranja"),
             ("Overdue reviews", len(b.pendientes), "rojo")]
    if r is not None:
        datos.append(("Next actions", r.total_acciones, ""))
    return ("<div class=\"totales\">\n" + "".join(
        f"<div class=\"total{' ' + clase if clase and n else ''}\"><strong>{n}</strong> {_e(nombre)}</div>\n"
        for nombre, n, clase in datos) + "</div>\n")


def inicio(b: Bandeja, r: Resumen | None = None, barra: str = "", hoy: _dt.date | None = None) -> str:
    """The inbox page: a configuration error, or the search form, warnings, totals and the cards."""
    cabecera = "<h1>ratifact inbox</h1>\n"
    if b.error_config:
        return _pagina("ratifact inbox", cabecera + f"<p class=\"avisos\">{_e(b.error_config)}</p>\n", barra)
    hoy = hoy or registros._ahora().date()
    leidos = b.proyectos - len(b.avisos)
    partes = [cabecera, f"<p class=\"sub\">Read-only. {leidos} of {b.proyectos} projects read. "
                        "Decisions are still accepted from your client.</p>\n", _form_busqueda(),
              "<p class=\"nav\">" + enlace("/tasks", "Open tasks") + "</p>\n"]
    if b.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Projects not read ({len(b.avisos)})</h2>\n<ul>\n")
        partes.extend(f"<li><strong>{enlace(url_proyecto(a.proyecto), a.proyecto)}</strong>: {_e(a.motivo)}</li>\n"
                      for a in b.avisos)
        partes.append("</ul>\n</div>\n")
    partes.append(_totales(b, r))
    partes.append("<div class=\"rejilla\">\n")
    for (titulo, columna, vacio), filas in zip(GRUPOS, (b.decisiones, b.tareas, b.pendientes)):
        partes.append(_grupo(titulo, columna, vacio, filas, hoy, filas is b.pendientes))
    if r is not None:
        partes.append(secciones(r))
    partes.append("</div>\n")
    return _pagina("ratifact inbox", "".join(partes), barra)
