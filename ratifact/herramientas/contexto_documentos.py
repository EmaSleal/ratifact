"""Herramientas de contexto: list_projects y get_context (con sus ayudas: aviso de INDEX.md y cabecera)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from ratifact import build as _build
from ratifact.app import _ejecutar, herramienta
from ratifact.catalogo import _bloque_objetivos, _bloque_pendientes
from ratifact.config import ErrorMemoria, _es_repo, _mem, _proyectos, _raiz, _repos, _valor
from ratifact.esquema import _bloqueo, _idioma_contenido, _version_esquema
from ratifact.herramientas.decisiones_visibilidad import _linea_propuestas
from ratifact.idioma import linea_contenido
from ratifact.integraciones import registro as _integraciones
from ratifact.registros import _resumen_tareas


# ───────────────────────── herramientas ─────────────────────────


@herramienta
def list_projects() -> str:
    """Lists the registered projects, their code folder and whether they already have a memory."""
    def f():
        filas = []
        for nombre, p in _proyectos().items():
            ruta = Path(_valor(p, "ruta")).expanduser()
            try:
                mem = _mem(nombre)
                estado = (f"[memory ready · schema v{_version_esquema(mem)}]" if (mem / "INDEX.md").exists()
                          else "[no memory]")
            except ErrorMemoria as e:
                estado = f"[invalid configuration: {e}]"
            repos = _repos(nombre) if ruta.is_dir() else []
            filas.append(f"- {nombre}: {ruta} {estado}" + (f" · repos: {', '.join(repos)}" if repos else ""))
        return "\n".join(filas) or "(no projects)"
    return _ejecutar(f)


UMBRAL_INDICE = 5   # cambios en la memoria tras los cuales INDEX.md se considera desactualizado
def _aviso_indice(proyecto: str) -> str:
    """Si INDEX.md quedó atrás respecto de la memoria, lo dice explícitamente al cargar contexto."""
    mem = _mem(proyecto)
    if not _es_repo(mem):
        return ""
    def git(*a):
        return subprocess.run(["git", "-C", str(mem), *a], capture_output=True, text=True).stdout.strip()
    ultimo = git("log", "-1", "--format=%h|%ad", "--date=short", "--", "INDEX.md")
    if not ultimo:
        return ""
    sha, fecha = ultimo.split("|")
    cambios = git("log", "--format=%s", f"{sha}..HEAD").splitlines()
    if len(cambios) < UMBRAL_INDICE:
        return ""
    return (f"⚠ INDEX.md is out of date: {len(cambios)} changes in the memory since {fecha}. "
            "The status summary above may not reflect reality; cross-check it with decisions and tasks, "
            "and offer the user to regenerate it with update_index (or with the close prompt).")


@herramienta
def get_context(project: str) -> str:
    """Start of a chat: returns INDEX.md, active objectives (if any) and the open items grouped by class (actionable
    and waiting with their next step, incubated as counts per target version, unclassified with date; read the detail
    with read_document). Call it before answering.
    The first line is `ratifact <build>` (version + content hash of the running server). Below it, a ⚠ line when
    this server process is older than the installation on disk (restart the client) or when the local source it was
    installed from is newer than the installation (reinstall).
    Proposed decisions are listed with their age and oldest items are flagged for a small decision batch.
    At the end, if optional integrations are active (codegraph, gentle-ai, engram…), one line listing them and their
    planning guidance; that guidance is conditional: follow it only if you have their tools."""
    proyecto = project

    def f():
        mem = _mem(proyecto)
        if _es_repo(mem):
            with _bloqueo(proyecto):        # verifica y, si hace falta, migra el esquema antes de leer
                pass
        partes = []
        raiz = _raiz(proyecto, verificar_existe=False)
        if not raiz.is_dir():
            partes.append(f"⚠ The registered path of '{proyecto}' no longer exists on disk ({raiz}); the memory "
                          f"context below is still valid. Fix it with update_project(\"{proyecto}\", "
                          "path=\"<new path>\").")
        indice = mem / "INDEX.md"
        partes.append(indice.read_text(encoding="utf-8") if indice.exists() else "(INDEX.md does not exist)")
        objetivos = _bloque_objetivos(proyecto)
        if objetivos:
            partes.append(objetivos)
        partes.append(_bloque_pendientes(proyecto))     # ADR-026: del catálogo, no abiertas.md
        linea_propuestas = _linea_propuestas(mem)
        if linea_propuestas:
            partes.append(linea_propuestas)
        tareas = _resumen_tareas(proyecto)
        if tareas:
            partes.append("# Active code tasks\n" + "\n".join(tareas))
        aviso = _aviso_indice(proyecto)
        if aviso:
            partes.append(aviso)
        idioma = _idioma_contenido(mem)
        partes.append(linea_contenido(idioma))
        integraciones = _integraciones._bloque_contexto(proyecto)
        if integraciones:
            partes.append(integraciones)
        return _cabecera() + "\n\n" + "\n\n---\n\n".join(partes)
    return _ejecutar(f)


def _cabecera() -> str:
    """ADR-037 §2 and §4: `ratifact <build>` on the first line and, below it, the stale-server warning and the
    local-source warning when they apply."""
    lineas = [f"ratifact {_build.build_id()}"]
    if _build.obsoleto():
        lineas.append(_build.aviso_obsoleto())
    fuente = _build.aviso_fuente()
    if fuente:
        lineas.append(fuente)
    return "\n".join(lineas)
