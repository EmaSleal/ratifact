"""Avisos de las herramientas de tareas que no pertenecen a una sola herramienta."""
from __future__ import annotations

from ratifact.catalogo import _registros_en
from ratifact.registros import _ids_resuelve


def _recordatorio_resuelve(proyecto: str, resuelve: str) -> str:
    """Al integrar (ADR-027, P-016): los pendientes declarados en `resolves` que siguen abiertos, con qué hacer en cada
    caso. Uno parcial dice cómo registrar lo que falta: una nota anexada al pendiente, o cerrarlo y abrir otro."""
    abiertos = {r.id: r.ruta for r in _registros_en(proyecto, "P") if r.estado == "open"} if resuelve else {}
    return "\n".join(
        f"{i} (partial) is still open: record what remains — append a note to its file with "
        f'update_document("{proyecto}", "{abiertos[i]}", "<what remains>", mode="append"), or close it with '
        f'close_pending("{proyecto}", "{i}", ...) and add the remainder with add_pending("{proyecto}", ...)'
        if parcial else
        f'{i} is still open: close it with close_pending("{proyecto}", "{i}", ...) if it was resolved'
        for i, parcial in _ids_resuelve(resuelve) if i in abiertos)
