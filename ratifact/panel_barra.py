"""Navigation sidebar of the `ratifact web` data pages: Inbox, Open tasks, Flow and every registered project in
alphabetical order, each with how many items wait for the user. Built from the request's own read of the records
(never a second one) and with the same membership rule as the inbox groups (`panel_datos.esperan`), without the git
history. Error pages never get it. Every text is escaped and every link is an internal path."""
from __future__ import annotations

import datetime as _dt

from ratifact.panel_datos import Lectura, esperan
from ratifact.panel_html_base import _e, url_proyecto
from ratifact.panel_tareas import CERRADAS

NOMBRE = "Project navigation"
NO_DISPONIBLE = "The project list is not available."


def cuentas(lectura: Lectura, hoy: _dt.date) -> dict[str, int | None]:
    """Items waiting for the user per registered project, by name; None for a project that could not be read."""
    salida: dict[str, int | None] = {a.proyecto: None for a in lectura.avisos}
    for nombre, (_, filas) in lectura.datos.items():
        salida[nombre] = sum(len(grupo) for grupo in esperan(filas, hoy))
    return salida


def tareas_abiertas(lectura: Lectura) -> int:
    return sum(r.estado not in CERRADAS for _, filas in lectura.datos.values() for r in filas["T"])


def _vinculo(href: str, texto: str, marca: str = "") -> str:
    assert href.startswith("/") and not href.startswith("//")
    atributo = f" aria-current=\"{marca}\"" if marca else ""
    return f"<a href=\"{_e(href)}\"{atributo}>{_e(texto)}</a>"


def _cuenta(n: int, singular: str, plural: str, resto: str) -> str:
    texto = f"{singular if n == 1 else plural} {resto}".strip()
    return f"<span class=\"cuenta\">{n}<span class=\"oculto\"> {texto}</span></span>"


def _nav(items: list[str]) -> str:
    return (f"<nav class=\"barra\" aria-label=\"{NOMBRE}\">\n<ul>\n" + "".join(f"<li>{i}</li>\n" for i in items)
            + "</ul>\n</nav>\n")


def _marca(actual: str, es_el_proyecto: bool) -> str:
    """aria-current of a project entry: "page" on the project's own page, "true" on a record or document of it."""
    return {"proyecto": "page", "dentro": "true"}.get(actual, "") if es_el_proyecto else ""


def barra(actual: str, lectura: Lectura | None, hoy: _dt.date, proyecto: str = "") -> str:
    """Sidebar HTML for a page. `actual` is "inbox", "tasks", "flow", "search", "proyecto" (the project's own page)
    or "dentro" (a record or document of `proyecto`). Without `lectura`, or if the sidebar cannot be computed, the
    page still opens and the sidebar says it is not available. Empty when the configuration cannot be read."""
    if lectura is not None and lectura.error_config:
        return ""
    try:
        if lectura is None:
            raise ValueError("no read")
        nombres = sorted([*lectura.datos, *(a.proyecto for a in lectura.avisos)], key=lambda n: (n.casefold(), n))
        por_proyecto = cuentas(lectura, hoy)
        abiertas = tareas_abiertas(lectura)
        items = [_vinculo("/", "Inbox", "page" if actual == "inbox" else ""),
                 _vinculo("/tasks", "Open tasks", "page" if actual == "tasks" else "")
                 + _cuenta(abiertas, "open task", "open tasks", ""),
                 _vinculo("/flow", "Flow", "page" if actual == "flow" else "")]
        for n in nombres:
            marca = _marca(actual, n == proyecto)
            cuenta = por_proyecto[n]
            extra = ("<span class=\"noleido\">not read</span>" if cuenta is None
                     else _cuenta(cuenta, "item", "items", "waiting for you") if cuenta else "")
            items.append(_vinculo(url_proyecto(n), n, marca) + extra)
        return _nav(items)
    except Exception:       # a failing sidebar never takes the page down
        return (f"<nav class=\"barra\" aria-label=\"{NOMBRE}\">\n<p class=\"vacio\">{NO_DISPONIBLE}</p>\n"
                "<ul>\n<li>" + _vinculo("/", "Inbox", "page" if actual == "inbox" else "") + "</li>\n<li>"
                + _vinculo("/tasks", "Open tasks", "page" if actual == "tasks" else "") + "</li>\n<li>"
                + _vinculo("/flow", "Flow", "page" if actual == "flow" else "") + "</li>\n</ul>\n</nav>\n")
