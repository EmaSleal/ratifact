"""HTML of `ratifact web`: one static page, no JavaScript and no network resources. Every text that comes from a
record or from the configuration is escaped here."""
from __future__ import annotations

from html import escape

from ratifact.panel_datos import Bandeja, Fila

# Blocks scripts, external resources, forms and framing; only the page's own inline <style> is allowed.
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")

_ESTILO = """
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 64rem; padding: 0 1rem; color: #1c1c1c; }
h1 { font-size: 1.5rem; margin-bottom: .25rem; }
h2 { font-size: 1.1rem; margin-top: 2rem; border-bottom: 1px solid #ddd; padding-bottom: .25rem; }
p.sub { color: #555; margin-top: 0; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: .3rem .5rem; border-bottom: 1px solid #eee; vertical-align: top; }
th { color: #555; font-weight: 600; }
td.id, td.fecha { white-space: nowrap; font-variant-numeric: tabular-nums; }
.vacio { color: #555; font-style: italic; }
.avisos { background: #fff4e5; border: 1px solid #f0c27b; padding: .5rem 1rem; }
"""

# (title of the group, header of its date column, text when empty)
GRUPOS = (("Proposed decisions", "Date", "No proposed decisions."),
          ("Tasks in review", "Date", "No tasks in review."),
          ("Waiting items past their review date", "Review", "No waiting items past their review date."))


def _e(texto: str) -> str:
    return escape(str(texto), quote=True)


def _pagina(titulo: str, cuerpo: str) -> str:
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{_e(titulo)}</title>\n<style>{_ESTILO}</style>\n</head>\n<body>\n{cuerpo}</body>\n</html>\n")


def _grupo(titulo: str, columna_fecha: str, texto_vacio: str, filas: list[Fila]) -> str:
    partes = [f"<h2>{_e(titulo)} ({len(filas)})</h2>\n"]
    if not filas:
        partes.append(f"<p class=\"vacio\">{_e(texto_vacio)}</p>\n")
        return "".join(partes)
    partes.append(f"<table>\n<tr><th>Project</th><th>Id</th><th>Title</th><th>{_e(columna_fecha)}</th></tr>\n")
    for f in filas:
        partes.append(f"<tr><td>{_e(f.proyecto)}</td><td class=\"id\">{_e(f.id)}</td><td>{_e(f.titulo)}</td>"
                      f"<td class=\"fecha\">{_e(f.fecha)}</td></tr>\n")
    partes.append("</table>\n")
    return "".join(partes)


def inicio(b: Bandeja) -> str:
    """The inbox page: a configuration error, or the three groups plus the projects that could not be read."""
    cabecera = "<h1>ratifact inbox</h1>\n"
    if b.error_config:
        return _pagina("ratifact inbox", cabecera + f"<p class=\"avisos\">{_e(b.error_config)}</p>\n")
    leidos = b.proyectos - len(b.avisos)
    partes = [cabecera, f"<p class=\"sub\">Read-only. {leidos} of {b.proyectos} projects read. "
                        "Decisions are still accepted from your client.</p>\n"]
    if b.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Projects not read ({len(b.avisos)})</h2>\n<ul>\n")
        partes.extend(f"<li><strong>{_e(a.proyecto)}</strong>: {_e(a.motivo)}</li>\n" for a in b.avisos)
        partes.append("</ul>\n</div>\n")
    for (titulo, columna, vacio), filas in zip(GRUPOS, (b.decisiones, b.tareas, b.pendientes)):
        partes.append(_grupo(titulo, columna, vacio, filas))
    return _pagina("ratifact inbox", "".join(partes))


def error(estado: int, mensaje: str) -> str:
    """Small page for 403/404/405/500 responses: the status and a fixed message, never a traceback."""
    return _pagina(f"ratifact: {estado}", f"<h1>{estado}</h1>\n<p>{_e(mensaje)}</p>\n")
