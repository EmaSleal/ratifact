"""HTML of `ratifact web`: static pages, no JavaScript and no network resources. Every text that comes from a
record, a document, a query or the configuration is escaped here, and the only links are internal paths starting
with "/"."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from ratifact.panel_busqueda import Busqueda, Resultado
from ratifact.panel_datos import Bandeja, Fila
from ratifact.panel_docs import ListaDocs, PaginaDoc
from ratifact.panel_ficha import Ficha, Pagina
from ratifact.plurales import contar

# Blocks scripts, external resources and framing; only the page's own inline <style> and GET /search are allowed.
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'self'; "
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
p.nav { margin-bottom: 1rem; }
a { color: #0b57a4; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #f7f7f7; border: 1px solid #e5e5e5;
      padding: .75rem; font-size: .9rem; }
form.buscar { display: flex; gap: .5rem; margin: 1rem 0; }
form.buscar input { flex: 1; padding: .4rem .6rem; font-size: 1rem; }
form.buscar button { padding: .4rem .9rem; font-size: 1rem; }
"""

# (title of the group, header of its date column, text when empty)
GRUPOS = (("Proposed decisions", "Date", "No proposed decisions."),
          ("Tasks in review", "Waiting since", "No tasks in review."),
          ("Waiting items past their review date", "Review", "No waiting items past their review date."))


def _e(texto: str) -> str:
    return escape(str(texto), quote=True)


def url_proyecto(proyecto: str) -> str:
    return "/p/" + quote(proyecto, safe="")


def url_registro(proyecto: str, id_: str) -> str:
    return f"{url_proyecto(proyecto)}/{quote(id_, safe='')}"


def url_documentos(proyecto: str) -> str:
    return "/d/" + quote(proyecto, safe="")


def url_documento(proyecto: str, ruta: str) -> str:
    return f"{url_documentos(proyecto)}/" + "/".join(quote(s, safe="") for s in ruta.split("/"))


def enlace(href: str, texto: str) -> str:
    """A link to an internal path (always starts with "/"; never another scheme or host)."""
    if not href.startswith("/") or href.startswith("//"):
        raise ValueError("only internal links")
    return f"<a href=\"{_e(href)}\">{_e(texto)}</a>"


def _pagina(titulo: str, cuerpo: str) -> str:
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{_e(titulo)}</title>\n<style>{_ESTILO}</style>\n</head>\n<body>\n{cuerpo}</body>\n</html>\n")


def _form_busqueda(consulta: str = "") -> str:
    return ("<form class=\"buscar\" method=\"get\" action=\"/search\">\n"
            f"<input type=\"search\" name=\"q\" value=\"{_e(consulta)}\" placeholder=\"Search all projects\">\n"
            "<button type=\"submit\">Search</button>\n</form>\n")


def _grupo(titulo: str, columna_fecha: str, texto_vacio: str, filas: list[Fila]) -> str:
    partes = [f"<h2>{_e(titulo)} ({len(filas)})</h2>\n"]
    if not filas:
        partes.append(f"<p class=\"vacio\">{_e(texto_vacio)}</p>\n")
        return "".join(partes)
    partes.append(f"<table>\n<tr><th>Project</th><th>Id</th><th>Title</th><th>{_e(columna_fecha)}</th></tr>\n")
    for f in filas:
        partes.append(f"<tr><td>{enlace(url_proyecto(f.proyecto), f.proyecto)}</td>"
                      f"<td class=\"id\">{enlace(url_registro(f.proyecto, f.id), f.id)}</td><td>{_e(f.titulo)}</td>"
                      f"<td class=\"fecha\">{_e(f.fecha)}</td></tr>\n")
    partes.append("</table>\n")
    return "".join(partes)


def inicio(b: Bandeja) -> str:
    """The inbox page: a configuration error, or the search form, warnings and three groups."""
    cabecera = "<h1>ratifact inbox</h1>\n"
    if b.error_config:
        return _pagina("ratifact inbox", cabecera + f"<p class=\"avisos\">{_e(b.error_config)}</p>\n")
    leidos = b.proyectos - len(b.avisos)
    partes = [cabecera, f"<p class=\"sub\">Read-only. {leidos} of {b.proyectos} projects read. "
                        "Decisions are still accepted from your client.</p>\n", _form_busqueda()]
    if b.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Projects not read ({len(b.avisos)})</h2>\n<ul>\n")
        partes.extend(f"<li><strong>{enlace(url_proyecto(a.proyecto), a.proyecto)}</strong>: {_e(a.motivo)}</li>\n"
                      for a in b.avisos)
        partes.append("</ul>\n</div>\n")
    for (titulo, columna, vacio), filas in zip(GRUPOS, (b.decisiones, b.tareas, b.pendientes)):
        partes.append(_grupo(titulo, columna, vacio, filas))
    return _pagina("ratifact inbox", "".join(partes))


_VOLVER = "<p class=\"nav\">" + "<a href=\"/\">&larr; Inbox</a>"


def _tabla(titulo: str, vacio: str, cabeceras: tuple[str, ...], filas: list[tuple[str, ...]]) -> str:
    """A group with its total: a table whose cells are already HTML, or the text that says it is empty."""
    partes = [f"<h2>{_e(titulo)} ({len(filas)})</h2>\n"]
    if not filas:
        return partes[0] + f"<p class=\"vacio\">{_e(vacio)}</p>\n"
    partes.append("<table>\n<tr>" + "".join(f"<th>{_e(c)}</th>" for c in cabeceras) + "</tr>\n")
    partes.extend("<tr>" + "".join(f"<td>{c}</td>" for c in fila) + "</tr>\n" for fila in filas)
    partes.append("</table>\n")
    return "".join(partes)


def ficha(f: Ficha) -> str:
    """Project page: INDEX.md, active objectives, open tasks, open items, decisions (proposed first) and documents."""
    titulo = f"ratifact: {f.proyecto}"
    partes = [_VOLVER + "</p>\n", f"<h1>{_e(f.proyecto)}</h1>\n",
              "<p class=\"sub\">Read-only project page. Decisions are still accepted from your client.</p>\n"]
    if f.motivo:
        partes.append(f"<p class=\"avisos\">This project could not be read: {_e(f.motivo)}</p>\n")
        return _pagina(titulo, "".join(partes))

    def ref(r) -> str:
        return enlace(url_registro(f.proyecto, r.id), r.id)
    partes.append("<h2>INDEX.md</h2>\n" + (f"<pre>{_e(f.indice)}</pre>\n" if not f.aviso_indice
                                           else f"<p class=\"vacio\">{_e(f.aviso_indice)}</p>\n"))
    partes.append(_tabla("Active objectives", "No active objectives.", ("Id", "Title", "Metric"),
                         [(ref(r), _e(r.titulo), _e(r.metric)) for r in f.objetivos]))
    partes.append(_tabla("Open tasks", "No open tasks.", ("Id", "Title", "Status"),
                         [(ref(r), _e(r.titulo), _e(r.estado)) for r in f.tareas]))
    partes.append(_tabla("Open items", "No open items.", ("Id", "Title", "Class", "Next step"),
                         [(ref(r), _e(r.titulo), _e(r.kind), _e(r.next)) for r in f.pendientes]))
    partes.append(_tabla("Decisions", "No decisions.", ("Id", "Title", "Status"),
                         [(ref(r), _e(r.titulo), _e(r.estado)) for r in f.decisiones]))
    partes.append(f"<h2>Documents ({f.documentos})</h2>\n")
    if f.aviso_documentos:
        partes.append(f"<p class=\"avisos\">{_e(f.aviso_documentos)}</p>\n")
    partes.append(f"<p>{enlace(url_documentos(f.proyecto), 'View documents')}</p>\n")
    return _pagina(titulo, "".join(partes))


def registro(r: Pagina) -> str:
    """Record page: project, id, title, status and the whole file as stored (escaped, never interpreted)."""
    partes = [_VOLVER + " &middot; " + enlace(url_proyecto(r.proyecto), r.proyecto) + "</p>\n",
              f"<h1>{_e(r.id)}" + (f" &mdash; {_e(r.titulo)}" if r.titulo else "") + "</h1>\n",
              f"<p class=\"sub\">Project: {_e(r.proyecto)}"
              + (f" &middot; Status: {_e(r.estado)}" if r.estado else "") + "</p>\n"]
    if r.motivo:
        partes.append(f"<p class=\"avisos\">{_e(r.motivo)}</p>\n")
    else:
        partes.append(f"<pre>{_e(r.texto)}</pre>\n")
    return _pagina(f"ratifact: {r.proyecto} {r.id}", "".join(partes))


def documentos(lista: ListaDocs) -> str:
    """Project documents page: `.md` and `.txt` files grouped by folder in stable order."""
    titulo = f"ratifact: {lista.proyecto} documents"
    partes = [_VOLVER + " &middot; " + enlace(url_proyecto(lista.proyecto), lista.proyecto) + "</p>\n",
              f"<h1>Documents &mdash; {_e(lista.proyecto)}</h1>\n"]
    if lista.motivo:
        partes.append(f"<p class=\"avisos\">This project could not be read: {_e(lista.motivo)}</p>\n")
        return _pagina(titulo, "".join(partes))
    partes.append(f"<p class=\"sub\">Read-only project documents ({contar(lista.total, 'document')}).</p>\n")
    if lista.aviso_codigo:
        partes.append(f"<p class=\"avisos\">{_e(lista.aviso_codigo)}</p>\n")
    if not lista.grupos:
        partes.append("<p class=\"vacio\">No documents.</p>\n")
        return _pagina(titulo, "".join(partes))
    for carpeta, rutas in lista.grupos:
        partes.append(f"<h2>{_e(carpeta)} ({len(rutas)})</h2>\n<ul>\n")
        partes.extend(f"<li>{enlace(url_documento(lista.proyecto, r), r)}</li>\n" for r in rutas)
        partes.append("</ul>\n")
    return _pagina(titulo, "".join(partes))


def documento(doc: PaginaDoc) -> str:
    """Single document page: full plain text with line wrap and links to list, project page and inbox."""
    nav = (_VOLVER + " &middot; " + enlace(url_proyecto(doc.proyecto), doc.proyecto)
           + " &middot; " + enlace(url_documentos(doc.proyecto), "Documents") + "</p>\n")
    partes = [nav, f"<h1>{_e(doc.ruta)}</h1>\n",
              f"<p class=\"sub\">Project: {_e(doc.proyecto)} &middot; Read-only plain text.</p>\n"]
    if doc.motivo:
        partes.append(f"<p class=\"avisos\">{_e(doc.motivo)}</p>\n")
    else:
        partes.append(f"<pre>{_e(doc.texto)}</pre>\n")
    return _pagina(f"ratifact: {doc.proyecto} {doc.ruta}", "".join(partes))


def _href_resultado(r: Resultado) -> str:
    if r.clase == "registro":
        return url_registro(r.proyecto, r.id_o_ruta)
    if r.clase == "indice":
        return url_proyecto(r.proyecto)
    return url_documento(r.proyecto, r.id_o_ruta)


def busqueda(res: Busqueda) -> str:
    """Cross-project search results page: GET form, warnings for incomplete projects/skipped files, and groups."""
    partes = [_VOLVER + "</p>\n", "<h1>Search</h1>\n", _form_busqueda(res.consulta)]
    if res.error_config:
        partes.append(f"<p class=\"avisos\">{_e(res.error_config)}</p>\n")
        return _pagina("ratifact: search", "".join(partes))
    if res.error:
        partes.append(f"<p class=\"avisos\">{_e(res.error)}</p>\n")
        return _pagina("ratifact: search", "".join(partes))
    if res.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Incomplete search ({len(res.avisos)})</h2>\n")
        resumen_omitidos = []
        if res.omitidos_ilegibles:
            resumen_omitidos.append(f"{contar(res.omitidos_ilegibles, 'unreadable file')} skipped")
        if res.omitidos_tamano:
            resumen_omitidos.append(f"{contar(res.omitidos_tamano, 'file')} over the size limit skipped")
        if resumen_omitidos:
            partes.append(f"<p>Skipped files: {_e(', '.join(resumen_omitidos))}.</p>\n")
        partes.append("<ul>\n")
        partes.extend(f"<li><strong>{enlace(url_proyecto(a.proyecto), a.proyecto)}</strong>: {_e(a.motivo)}</li>\n"
                      for a in res.avisos)
        partes.append("</ul>\n</div>\n")
    if not res.grupos:
        partes.append("<p class=\"vacio\">No matches.</p>\n")
        return _pagina(f"ratifact: search {res.consulta}", "".join(partes))
    for g in res.grupos:
        partes.append(f"<h2>{enlace(url_proyecto(g.proyecto), g.proyecto)} ({g.total})</h2>\n"
                      "<table>\n<tr><th>Project</th><th>Id / Path</th><th>Title</th><th>Status</th>"
                      "<th>Match</th></tr>\n")
        for f in g.filas:
            partes.append(f"<tr><td>{enlace(url_proyecto(f.proyecto), f.proyecto)}</td>"
                          f"<td class=\"id\">{enlace(_href_resultado(f), f.id_o_ruta)}</td>"
                          f"<td>{_e(f.titulo)}</td><td>{_e(f.estado)}</td><td>{_e(f.fragmento)}</td></tr>\n")
        partes.append("</table>\n")
        if g.omitidos:
            partes.append(f"<p class=\"sub\">{contar(g.omitidos, 'more match', 'more matches')} omitted in "
                          f"{_e(g.proyecto)}.</p>\n")
    return _pagina(f"ratifact: search {res.consulta}", "".join(partes))


def error(estado: int, mensaje: str) -> str:
    """Small page for 403/404/405/500 responses: the status and a fixed message, never a traceback."""
    return _pagina(f"ratifact: {estado}", f"<h1>{estado}</h1>\n<p>{_e(mensaje)}</p>\n")
