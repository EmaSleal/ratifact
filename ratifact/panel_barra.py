"""Navigation sidebar of the `ratifact web` data pages. The server builds it for each data page and hands the
resulting HTML to the page builders; error pages never receive it."""
from __future__ import annotations

from ratifact.panel_datos import Lectura


def barra(actual: str, lectura: Lectura | None = None) -> str:
    """HTML of the sidebar for the current page (`actual` is "inbox", "tasks" or the project name), reusing the
    request's `lectura` when the page already read the records. Empty for now: no sidebar is rendered."""
    return ""
