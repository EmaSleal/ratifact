"""Shared pieces of the `ratifact web` HTML: the CSP, the page frame and style, escaping, internal links and
small table helpers. Every text that comes from a record, a document, a query or the configuration is escaped
here, and the only links are internal paths starting with "/"."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from ratifact.panel_estilos import ESTILO

# Blocks scripts, external resources and framing; only the page's own inline <style> and GET /search are allowed.
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'")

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


def _documento(titulo: str, cuerpo: str) -> str:
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{_e(titulo)}</title>\n<style>{ESTILO}</style>\n</head>\n<body>\n{cuerpo}</body>\n</html>\n")


def _pagina(titulo: str, cuerpo: str, barra: str = "") -> str:
    """Shell of a page with data. `barra` is the already-escaped navigation HTML; empty means none."""
    clase = "marco" if barra else "marco solo"
    return _documento(titulo, f"<div class=\"{clase}\">\n{barra}<main>\n{cuerpo}</main>\n</div>\n")


def _pagina_error(titulo: str, cuerpo: str) -> str:
    """Shell of the 403/404/405/500 pages: no navigation and no data, by construction."""
    return _documento(titulo, cuerpo)


def _form_busqueda(consulta: str = "") -> str:
    return ("<form class=\"buscar\" method=\"get\" action=\"/search\">\n"
            f"<input type=\"search\" name=\"q\" value=\"{_e(consulta)}\" placeholder=\"Search all projects\">\n"
            "<button type=\"submit\">Search</button>\n</form>\n")


_VOLVER = "<p class=\"nav\">" + "<a href=\"/\">&larr; Inbox</a>"


def _tabla(titulo: str, vacio: str, cabeceras: tuple[str, ...], filas: list[tuple[str, ...]],
           total: int | None = None) -> str:
    """A group with its total: a table whose cells are already HTML, or the text that says it is empty."""
    partes = [f"<h2>{_e(titulo)} ({len(filas) if total is None else total})</h2>\n"]
    if not filas:
        return partes[0] + f"<p class=\"vacio\">{_e(vacio)}</p>\n"
    partes.append("<table>\n<tr>" + "".join(f"<th>{_e(c)}</th>" for c in cabeceras) + "</tr>\n")
    partes.extend("<tr>" + "".join(f"<td>{c}</td>" for c in fila) + "</tr>\n" for fila in filas)
    partes.append("</table>\n")
    return "".join(partes)
