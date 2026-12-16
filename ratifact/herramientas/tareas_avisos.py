"""Avisos y guías de las herramientas de tareas."""
from __future__ import annotations

from ratifact import delegacion as _delegacion
from ratifact import modelos as _modelos
from ratifact import workers as _workers
from ratifact.catalogo import _registros_en
from ratifact.config import _mem
from ratifact.esquema import _idioma_contenido
from ratifact.idioma import bloque_idioma
from ratifact.integraciones import registro as _integraciones
from ratifact.registros import _ids_resuelve
from ratifact.rutas_temporales import primera_ruta_temporal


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


def _guia_update_task(proyecto: str, entrada: dict, meta: dict, nuevo: str, resultado: str,
                      correccion, aviso_base: str = "") -> str:
    """Arma la guía o avisos de la respuesta de update_task según el nuevo estado."""
    if nuevo == "in_progress":
        partes = (bloque_idioma(_idioma_contenido(_mem(proyecto))), _integraciones._guia_en_curso(proyecto),
                  _modelos.bloque(entrada), _delegacion.bloque(entrada, meta))
        return "\n\n".join(p for p in partes if p)
    if nuevo == "merged":
        return _recordatorio_resuelve(proyecto, meta.get("resolves", ""))
    avisos: list[str] = []
    if nuevo == "in_review":   # also re-evaluated on a Workers-line-only correction
        routing = meta.get("routing", "")
        politica = _delegacion.politica_de_routing(routing) or _delegacion.efectiva(entrada, meta)[0]
        av = _delegacion.aviso_in_review(politica, resultado, routing)
        if av:
            avisos.append(av)
    if nuevo == "in_review" and not correccion:
        falta = _workers.aviso_structure(resultado)
        if falta:
            avisos.append(falta)
        if aviso_base:
            avisos.append(aviso_base)
    if nuevo in ("in_review", "failed") and not correccion:
        tmp = primera_ruta_temporal(resultado)
        if tmp:
            avisos.append(f"⚠ The result references temporary path {tmp}; keep the result self-contained "
                          "(evidence belongs in the result or repository, not temporary files).")
    return "\n".join(avisos)
