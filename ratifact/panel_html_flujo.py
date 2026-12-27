"""HTML of the `/flow` page of `ratifact web`: a compact summary table on top (linking to each project's block) and
one detail block per registered project with time per status, longest wait, rework (always with its base, or
"no data"), current WIP and commits since the last INDEX.md update. Pure HTML + inline CSS, every text escaped,
internal links only, no good/bad colours."""
from __future__ import annotations

import hashlib

from ratifact.flujo_cifras import CifraEstado, CifrasFlujo, formatear_retrabajo, formatear_tiempos
from ratifact.panel_flujo import PERIODOS, ProyectoFlujo, VistaFlujo
from ratifact.panel_html_base import _VOLVER, _e, _pagina, enlace, url_proyecto
from ratifact.plurales import contar

NOTA = ('Note: rework depends on task size (larger tasks are more likely to return for corrections). '
        '"longest wait" compares only queue statuses (todo, in_review, changes_requested); in_progress is '
        'execution, not wait. It is informative, not a verdict — the longest queue usually forms in front of the '
        'constraint.')


def url_flujo(dias: int) -> str:
    return f"/flow?days={dias}"


def _periodos(actual: int) -> str:
    enlaces = []
    for d in PERIODOS:
        href = url_flujo(d)
        marca = ' aria-current="page"' if d == actual else ""
        enlaces.append(f'<a href="{_e(href)}"{marca}>{d} days</a>')
    return '<p class="periodos">Period: ' + " ".join(enlaces) + "</p>\n"


def _texto_index(commits: int | None) -> str:
    if commits is None:
        return "never committed"
    return f"{contar(commits, 'task/decision commit')} since last update"


def _fila_estado(cifra: CifraEstado, es_mayor: bool) -> str:
    med, prom = formatear_tiempos(cifra)
    cuenta = contar(cifra.tareas, "task") + (f" ({cifra.en_curso} ongoing)" if cifra.en_curso else "")
    marca = ' &middot; <span class="flujo-marca">longest wait</span>' if es_mayor else ""
    return (f'<tr><td>{_e(cifra.estado)}{marca}</td>'
            f'<td class="fecha"><span class="flujo-etq">Median: </span>{_e(med)}</td>'
            f'<td class="fecha"><span class="flujo-etq">Mean: </span>{_e(prom)}</td>'
            f'<td>{_e(cuenta)}</td></tr>\n')


def _ancla(proyecto: str) -> str:
    """Stable, pure-ASCII, collision-free fragment id for a project's detail block."""
    return "p-" + hashlib.sha256(proyecto.encode("utf-8")).hexdigest()[:12]


def _texto_mayor_espera(c: CifrasFlujo) -> str:
    if not c.mayor_espera:
        return "—"
    cifra = next(ce for ce in c.estados if ce.estado == c.mayor_espera)
    med, _ = formatear_tiempos(cifra)
    return f"{_e(c.mayor_espera)} &middot; {_e(med)}"


def _fila_resumen(p: ProyectoFlujo) -> str:
    enlace_bloque = f'<a href="#{_ancla(p.proyecto)}">{_e(p.proyecto)}</a>'
    if p.motivo or p.cifras is None:
        return (f'<tr><td>{enlace_bloque}</td>'
                '<td><span class="noleido">not read</span></td>'
                '<td><span class="flujo-etq">Longest wait: </span>—</td>'
                '<td><span class="flujo-etq">Rework: </span>—</td>'
                '<td><span class="flujo-etq">WIP: </span>—</td></tr>\n')
    if p.total_tareas == 0:
        return (f'<tr><td>{enlace_bloque}</td>'
                '<td><span class="flujo-etq">Measured: </span><span class="vacio">No tasks</span></td>'
                '<td><span class="flujo-etq">Longest wait: </span>—</td>'
                '<td class="flujo-num"><span class="flujo-etq">Rework: </span>no data</td>'
                '<td class="flujo-num"><span class="flujo-etq">WIP: </span>—</td></tr>\n')
    c = p.cifras
    if c.medidas == 0 and c.sin_datos == 0:
        medidas = '<span class="vacio">No tasks in period</span>'
    elif c.medidas == 0:
        medidas = '<span class="vacio">no data</span>'
    else:
        medidas = str(c.medidas)
    retrabajo = _e(formatear_retrabajo(c.retrabajo, c.medidas, "no data"))
    wip = str(sum(c.wip.values()))
    return (f'<tr><td>{enlace_bloque}</td>'
            f'<td class="flujo-num"><span class="flujo-etq">Measured: </span>{medidas}</td>'
            f'<td><span class="flujo-etq">Longest wait: </span>{_texto_mayor_espera(c)}</td>'
            f'<td class="flujo-num"><span class="flujo-etq">Rework: </span>{retrabajo}</td>'
            f'<td class="flujo-num"><span class="flujo-etq">WIP: </span>{wip}</td></tr>\n')


def _tabla_resumen(proyectos: list[ProyectoFlujo]) -> str:
    partes = ['<div class="flujo-resumen">\n<table>\n'
              '<tr><th>Project</th><th>Measured</th><th>Longest wait</th><th>Rework</th><th>WIP</th></tr>\n']
    partes.extend(_fila_resumen(p) for p in proyectos)
    partes.append('</table>\n</div>\n')
    return "".join(partes)


def _bloque_proyecto(p: ProyectoFlujo, dias: int) -> str:
    ancla = _ancla(p.proyecto)
    titulo = enlace(url_proyecto(p.proyecto), p.proyecto)
    if p.motivo or p.cifras is None:
        return (f'<section class="flujo-proyecto" id="{ancla}">\n'
                f'<h2>{titulo}<span class="noleido">not read</span></h2>\n'
                f'<p class="flujo-meta">Not read: {_e(p.motivo)}</p>\n'
                '</section>\n')
    c = p.cifras
    partes = [f'<section class="flujo-proyecto" id="{ancla}">\n', f'<h2>{titulo}</h2>\n']
    indice = _e(_texto_index(p.commits_desde_index))
    if p.total_tareas == 0:
        partes.append('<p class="vacio">No tasks.</p>\n')
        partes.append(f'<div class="flujo-datos">\n<p><strong>INDEX.md:</strong> {indice}</p>\n</div>\n')
        partes.append('</section>\n')
        return "".join(partes)

    wip = " &middot; ".join(f"{_e(e)} {n}" for e, n in c.wip.items())
    retrabajo = _e(formatear_retrabajo(c.retrabajo, c.medidas, "no data"))
    if c.medidas == 0 and c.sin_datos == 0:
        partes.append(f'<p class="vacio">No tasks in the last {dias} days.</p>\n')
    else:
        partes.append(f'<p class="flujo-meta">{_e(contar(c.medidas, "measured task"))} &middot; '
                      f'no data: {c.sin_datos}</p>\n')
        partes.append('<table>\n<tr><th>Status</th><th>Median</th><th>Mean</th><th>Tasks</th></tr>\n')
        partes.extend(_fila_estado(ce, ce.estado == c.mayor_espera) for ce in c.estados)
        partes.append('</table>\n')
    partes.append('<div class="flujo-datos">\n'
                  f'<p><strong>Rework:</strong> {retrabajo}</p>\n'
                  f'<p><strong>WIP:</strong> {wip}</p>\n'
                  f'<p><strong>INDEX.md:</strong> {indice}</p>\n'
                  '</div>\n</section>\n')
    return "".join(partes)


def flujo(v: VistaFlujo, barra: str = "") -> str:
    """The `/flow` page: period switcher, one block per registered project and the explanatory note."""
    partes = [_VOLVER + "</p>\n", "<h1>Flow</h1>\n",
              f'<p class="sub">Read-only. Time per status, rework and current work in progress over the last '
              f'{v.dias} days, from each memory&#x27;s git history.</p>\n']
    if v.error_config:
        partes.append(f'<p class="avisos">{_e(v.error_config)}</p>\n')
        return _pagina("ratifact: flow", "".join(partes), barra)
    partes.append(_periodos(v.dias))
    if not v.proyectos:
        partes.append('<p class="vacio">No projects registered.</p>\n')
    else:
        partes.append(_tabla_resumen(v.proyectos))
        partes.extend(_bloque_proyecto(p, v.dias) for p in v.proyectos)
    partes.append(f'<p class="flujo-nota">{_e(NOTA)}</p>\n')
    return _pagina("ratifact: flow", "".join(partes), barra)
