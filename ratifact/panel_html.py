"""HTML of `ratifact web`: static pages, no JavaScript and no network resources. Every text that comes from a
record, a document, a query or the configuration is escaped here, and the only links are internal paths starting
with "/"."""
from __future__ import annotations

from ratifact.panel_busqueda import Busqueda, Resultado
from ratifact.panel_datos import Bandeja, Fila
from ratifact.panel_docs import ListaDocs, PaginaDoc
from ratifact.panel_ficha import Ficha, Pagina
from ratifact.panel_html_resumen import secciones
from ratifact.panel_resumen import Resumen
from ratifact.panel_html_base import (CSP, _VOLVER, _e, _form_busqueda, _pagina, _pagina_error, _tabla, enlace,  # noqa: F401
                                      url_documento, url_documentos, url_proyecto, url_registro)
from ratifact.plurales import contar

# (title of the group, header of its date column, text when empty)
GRUPOS = (("Proposed decisions", "Date", "No proposed decisions."),
          ("Tasks in review", "Waiting since", "No tasks in review."),
          ("Waiting items past their review date", "Review", "No waiting items past their review date."))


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


def inicio(b: Bandeja, r: Resumen | None = None, barra: str = "") -> str:
    """The inbox page: a configuration error, or the search form, warnings and three groups."""
    cabecera = "<h1>ratifact inbox</h1>\n"
    if b.error_config:
        return _pagina("ratifact inbox", cabecera + f"<p class=\"avisos\">{_e(b.error_config)}</p>\n", barra)
    leidos = b.proyectos - len(b.avisos)
    partes = [cabecera, f"<p class=\"sub\">Read-only. {leidos} of {b.proyectos} projects read. "
                        "Decisions are still accepted from your client.</p>\n", _form_busqueda(),
              "<p class=\"nav\">" + enlace("/tasks", "Open tasks") + "</p>\n"]
    if b.avisos:
        partes.append(f"<div class=\"avisos\">\n<h2>Projects not read ({len(b.avisos)})</h2>\n<ul>\n")
        partes.extend(f"<li><strong>{enlace(url_proyecto(a.proyecto), a.proyecto)}</strong>: {_e(a.motivo)}</li>\n"
                      for a in b.avisos)
        partes.append("</ul>\n</div>\n")
    for (titulo, columna, vacio), filas in zip(GRUPOS, (b.decisiones, b.tareas, b.pendientes)):
        partes.append(_grupo(titulo, columna, vacio, filas))
    if r is not None:
        partes.append(secciones(r))
    return _pagina("ratifact inbox", "".join(partes), barra)


def ficha(f: Ficha, barra: str = "") -> str:
    """Project page: INDEX.md, active objectives, open tasks, open items, decisions (proposed first) and documents."""
    titulo = f"ratifact: {f.proyecto}"
    partes = [_VOLVER + "</p>\n", f"<h1>{_e(f.proyecto)}</h1>\n",
              "<p class=\"sub\">Read-only project page. Decisions are still accepted from your client.</p>\n"]
    if f.motivo:
        partes.append(f"<p class=\"avisos\">This project could not be read: {_e(f.motivo)}</p>\n")
        return _pagina(titulo, "".join(partes), barra)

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
    return _pagina(titulo, "".join(partes), barra)


def registro(r: Pagina, barra: str = "") -> str:
    """Record page: project, id, title, status and the whole file as stored (escaped, never interpreted)."""
    partes = [_VOLVER + " &middot; " + enlace(url_proyecto(r.proyecto), r.proyecto) + "</p>\n",
              f"<h1>{_e(r.id)}" + (f" &mdash; {_e(r.titulo)}" if r.titulo else "") + "</h1>\n",
              f"<p class=\"sub\">Project: {_e(r.proyecto)}"
              + (f" &middot; Status: {_e(r.estado)}" if r.estado else "") + "</p>\n"]
    if r.motivo:
        partes.append(f"<p class=\"avisos\">{_e(r.motivo)}</p>\n")
    else:
        partes.append(f"<pre>{_e(r.texto)}</pre>\n")
    return _pagina(f"ratifact: {r.proyecto} {r.id}", "".join(partes), barra)


def documentos(lista: ListaDocs, barra: str = "") -> str:
    """Project documents page: `.md` and `.txt` files grouped by folder in stable order."""
    titulo = f"ratifact: {lista.proyecto} documents"
    partes = [_VOLVER + " &middot; " + enlace(url_proyecto(lista.proyecto), lista.proyecto) + "</p>\n",
              f"<h1>Documents &mdash; {_e(lista.proyecto)}</h1>\n"]
    if lista.motivo:
        partes.append(f"<p class=\"avisos\">This project could not be read: {_e(lista.motivo)}</p>\n")
        return _pagina(titulo, "".join(partes), barra)
    partes.append(f"<p class=\"sub\">Read-only project documents ({contar(lista.total, 'document')}).</p>\n")
    if lista.aviso_codigo:
        partes.append(f"<p class=\"avisos\">{_e(lista.aviso_codigo)}</p>\n")
    if not lista.grupos:
        partes.append("<p class=\"vacio\">No documents.</p>\n")
        return _pagina(titulo, "".join(partes), barra)
    for carpeta, rutas in lista.grupos:
        partes.append(f"<h2>{_e(carpeta)} ({len(rutas)})</h2>\n<ul>\n")
        partes.extend(f"<li>{enlace(url_documento(lista.proyecto, r), r)}</li>\n" for r in rutas)
        partes.append("</ul>\n")
    return _pagina(titulo, "".join(partes), barra)


def documento(doc: PaginaDoc, barra: str = "") -> str:
    """Single document page: full plain text with line wrap and links to list, project page and inbox."""
    nav = (_VOLVER + " &middot; " + enlace(url_proyecto(doc.proyecto), doc.proyecto)
           + " &middot; " + enlace(url_documentos(doc.proyecto), "Documents") + "</p>\n")
    partes = [nav, f"<h1>{_e(doc.ruta)}</h1>\n",
              f"<p class=\"sub\">Project: {_e(doc.proyecto)} &middot; Read-only plain text.</p>\n"]
    if doc.motivo:
        partes.append(f"<p class=\"avisos\">{_e(doc.motivo)}</p>\n")
    else:
        partes.append(f"<pre>{_e(doc.texto)}</pre>\n")
    return _pagina(f"ratifact: {doc.proyecto} {doc.ruta}", "".join(partes), barra)


def _href_resultado(r: Resultado) -> str:
    if r.clase == "registro":
        return url_registro(r.proyecto, r.id_o_ruta)
    if r.clase == "indice":
        return url_proyecto(r.proyecto)
    return url_documento(r.proyecto, r.id_o_ruta)


def busqueda(res: Busqueda, barra: str = "") -> str:
    """Cross-project search results page: GET form, warnings for incomplete projects/skipped files, and groups."""
    partes = [_VOLVER + "</p>\n", "<h1>Search</h1>\n", _form_busqueda(res.consulta)]
    if res.error_config:
        partes.append(f"<p class=\"avisos\">{_e(res.error_config)}</p>\n")
        return _pagina("ratifact: search", "".join(partes), barra)
    if res.error:
        partes.append(f"<p class=\"avisos\">{_e(res.error)}</p>\n")
        return _pagina("ratifact: search", "".join(partes), barra)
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
        return _pagina(f"ratifact: search {res.consulta}", "".join(partes), barra)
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
    return _pagina(f"ratifact: search {res.consulta}", "".join(partes), barra)


def error(estado: int, mensaje: str) -> str:
    """Small page for 403/404/405/500 responses: the status and a fixed message, never a traceback."""
    return _pagina_error(f"ratifact: {estado}", f"<h1>{estado}</h1>\n<p>{_e(mensaje)}</p>\n")
