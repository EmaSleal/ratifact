"""Herramientas de alta y mantenimiento de proyectos: project_instructions, register_project (que también inicializa la
memoria de un proyecto registrado que no la tiene) y update_project."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from ratifact import delegacion as _delegacion
from ratifact import linea_base as _linea_base
from ratifact import modelos as _modelos
from ratifact.app import _ejecutar, herramienta
from ratifact.config import (BASE_PROYECTOS, CONFIG, MEM, ErrorMemoria, _clave_escritura, _es_repo, _mem,
                             _pista_nombre, _proyectos, _raiz, _repos, _repos_de, _sugerencia_nombre, _valor)
from ratifact.esquema import ARCHIVO_ESQUEMA, IDIOMA_NUEVAS, _bloqueo, _escribir_esquema
from ratifact.integraciones.registro import _parsear_integraciones
from ratifact.plantillas import PLANTILLA_AGENTES
from ratifact.proyectos_aux import (_actualizar_opciones_repo, _actualizar_pruebas, _detectar_pruebas,
                                    _detectar_pruebas_proyecto, _instrucciones, _linea_pruebas, _validar_ruta_proyecto,
                                    aplicar_premortem, nota_premortem, pregunta_premortem,
                                    validar_premortem, validar_repo_con_opciones)
from ratifact.registros import _commit, _escribir_atomico, _regenerar_vistas
from ratifact.vocabulario import CARPETAS_V1


def _inicializar_memoria(proyecto: str) -> str:
    """Crea la estructura .project/ vacía de un proyecto registrado (idempotente) en el esquema vigente (v2:
    decisions/, pending/, sessions/, tasks/, content_language "en"). Devuelve "Memory initialized · commit …" o ERROR."""

    def f():
        with _bloqueo(proyecto):
            mem = _mem(proyecto)
            for sub in CARPETAS_V1.values():
                (mem / sub).mkdir(parents=True, exist_ok=True)
            idx = mem / "INDEX.md"
            tocados = _regenerar_vistas(proyecto)
            if not idx.exists():
                _escribir_atomico(idx, f"# {proyecto}\n\n(Summary not written yet.)\n")
                tocados.append(idx)
            gi = mem / ".gitignore"
            _escribir_atomico(gi, ".lock\n*.tmp\n")
            tocados.append(gi)
            if not (mem / ARCHIVO_ESQUEMA).exists():
                tocados += _escribir_esquema(mem, IDIOMA_NUEVAS)
            if not _es_repo(mem):   # repo propio, independiente de la rama del código (ADR-010)
                subprocess.run(["git", "init", "-q", "-b", "main", str(mem)], capture_output=True)
                tocados = [p for p in mem.rglob("*") if p.is_file() and ".git" not in p.parts and p.name != ".lock"]
            return f"Memory initialized · commit {_commit(proyecto, tocados, 'inicializar memoria')}"
    return _ejecutar(f)


@herramienta
def project_instructions(project: str) -> str:
    """Returns, ready to copy, the Claude project instructions and the CLAUDE.md/AGENTS.md block with the right
    project name. Give them to the user as they are, without summarizing."""
    def f():
        _raiz(project)   # valida que exista
        return _instrucciones(project)
    return _ejecutar(f)


@herramienta
def register_project(name: str, path: str, memory: str = "", tests: str = "",
                     main_branch: str = "", size_baseline: str = "", premortem: str = "") -> str:
    """Registers a project: adds it to projects.json, initializes its memory (its own git repo) and returns the
    instructions to paste into Claude and into CLAUDE.md/AGENTS.md. If `name` is already registered but its memory
    folder is missing or empty, it only initializes that memory (the other arguments are ignored; change them with
    update_project) and returns the instructions; if the memory exists it is an error. `path`: the code folder (must exist inside the
    projects folder). `memory`: optional; by default <projects folder>/.ratifact/<name>, outside the code
    repository. `tests`: command to run the tests; if omitted it is detected (Maven, Gradle, npm/pnpm/yarn, Godot,
    pytest, cargo, go). `main_branch`: optional main branch name (defaults to trying main and master); valid git branch
    name without spaces or '..'. `size_baseline`: optional repository-relative path to the size-ratchet baseline file
    (no '..' or wildcards); in multi-repo projects set `main_branch` and `size_baseline` per repo with update_project.
    `premortem`: on | off, a short planning step before create_task (name what could bring a task back with corrections
    and turn each cause into a criterion); with `on`, the returned instructions include its text. Off by default. If
    omitted, it stays unset and the response asks you to ask the user; never choose for them. ratifact does not edit
    CLAUDE.md/AGENTS.md.
    Only with the user's confirmation."""
    nombre, ruta, memoria, pruebas = name, path, memory, tests

    def f():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,40}", nombre):
            raise ErrorMemoria("Invalid name: lowercase letters, digits, '-' and '_' (2–41 characters).")
        rama = _linea_base.validar_rama(main_branch) if main_branch.strip() else ""
        base = _linea_base.validar_ruta_base(size_baseline) if size_baseline.strip() else ""
        premortem_v = validar_premortem(premortem) if premortem.strip() else ""
        proyectos = _proyectos() if CONFIG.exists() else {}
        if nombre in proyectos:
            mem = _mem(nombre)
            if mem.is_dir() and any(mem.iterdir()):
                raise ErrorMemoria(f"'{nombre}' is already registered. Use project_instructions('{nombre}').")
            resultado = _inicializar_memoria(nombre)
            if resultado.startswith("ERROR") or "git failed" in resultado:
                raise ErrorMemoria(f"Could not initialize the memory of '{nombre}'. {resultado}")
            return (f"'{nombre}' was already registered but its memory was missing; only the memory was "
                    f"initialized (nothing else changed).\n{resultado}\n\n{_instrucciones(nombre)}")
        m = Path(memoria).expanduser().resolve() if memoria else BASE_PROYECTOS / ".ratifact" / nombre
        if m != BASE_PROYECTOS and BASE_PROYECTOS not in m.parents:
            raise ErrorMemoria(f"The memory must be inside {BASE_PROYECTOS}.")
        r = _validar_ruta_proyecto(ruta, m, alta=True)
        repos_r = _repos_de(r)
        if repos_r and (rama or base):
            raise ErrorMemoria(f"Multi-repo project ({', '.join(repos_r)}): set `main_branch` and `size_baseline` "
                               "per repository with `update_project`.")
        anterior = CONFIG.read_text(encoding="utf-8") if CONFIG.exists() else None
        modelo = next(iter(proyectos.values()), {})
        valores = {"ruta": str(r), "memoria": str(m), "escritura": [MEM, "docs"],
                   "pruebas": pruebas.strip() or _detectar_pruebas_proyecto(r)}
        entrada = {_clave_escritura(modelo, k): v for k, v in valores.items()}
        if rama and rama != _linea_base.HEREDAR:
            entrada[_linea_base.CLAVE_RAMA] = rama
        if base and base != _linea_base.HEREDAR:
            entrada[_linea_base.CLAVE_BASE] = base
        if premortem_v:
            aplicar_premortem(entrada, premortem_v)
        proyectos[nombre] = entrada
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        _escribir_atomico(CONFIG, json.dumps(proyectos, indent=2, ensure_ascii=False) + "\n")
        resultado = _inicializar_memoria(nombre)
        if resultado.startswith("ERROR") or "git failed" in resultado:
            if anterior is None:     # deshacer el alta: no dejar proyectos a medio registrar
                CONFIG.unlink()
            else:
                _escribir_atomico(CONFIG, anterior)
            raise ErrorMemoria(f"Could not initialize the memory; registration reverted. {resultado}")
        aviso = "" if _es_repo(r) else ("\n⚠ The code folder is not a git repository: documents in docs/ will "
                                        "not be versioned until you run `git init`.")
        repos = _repos(nombre)
        if repos:
            aviso = (f"\nMulti-repo project: {', '.join(repos)}. Each task says which one it works in; add the "
                     "block below to the CLAUDE.md/AGENTS.md of the root and of each repo."
                     + ("" if _es_repo(r) else " The root folder is not a repo: what is saved in its docs/ is "
                        "not versioned (use <repo>/docs/ or the memory)."))
        pregunta = "" if premortem_v else f"\n\n{pregunta_premortem(nombre)}"
        return f"{resultado}{aviso}\n\n{_instrucciones(nombre)}{pregunta}"
    return _ejecutar(f)


@herramienta
def update_project(name: str, path: str = "", tests: str = "", repo: str = "", redetect: bool = False,
                   integrations: str = "", models: str = "", delegation: str = "",
                   main_branch: str = "", size_baseline: str = "", premortem: str = "") -> str:
    """Updates a project already registered in projects.json without editing it by hand. Give at least one of
    `path`, `tests`, `repo`, `redetect=True`, `integrations`, `models`, `delegation`, `main_branch`, `size_baseline`
    or `premortem`; with none, it returns an error and leaves the file untouched.
    `path`: new code folder, when it moved. Same checks as register_project (inside the projects folder, an
    existing folder, and not containing the project's memory, which must live outside the code repository).
    If the project is multi-repo and the stored `tests` keeps keys that are no longer repos under the new path, the
    change is applied anyway but the response lists them and suggests `redetect=True`.
    `tests`: command the coding agent uses to verify tasks (/run-task). In multi-repo projects, `repo` says which
    repo it applies to.
    `repo`: repository name in a multi-repo project. Only allowed alone (redetects that repo's test command) or with
    per-repo options (`tests`, `redetect`, `main_branch`, `size_baseline`); passing it with any project-wide option
    (`path`, `integrations`, `models`, `delegation`, `premortem`) returns an error and changes nothing.
    `redetect`: True to detect the command again from the project files instead of giving it with `tests` (both at
    once are incompatible). In a single-repo project it redetects the whole command; in a multi-repo one it
    redetects all repos, or only `repo` if given.
    `integrations`: turns optional integrations of the project on or off, e.g. "codegraph=off,gentle-ai=auto"
    (values auto|off; default auto: used when detected). One turned off never appears in any response.
    `models`: the project's exceptions to the global models per role (settings.json next to projects.json), e.g.
    "explore=haiku,write=sonnet" (roles explore, write, verify; the value is the client's model name). "inherit"
    removes the project's exception for that role, which then uses the global one (or the session's model).
    `delegation`: the project's exception to the delegation policy (decided while planning; task > project >
    global): required | suggested | off; "inherit" removes it (the global policy in settings.json applies, default
    required). A task can still override it.
    `main_branch`: main branch name used instead of trying main/master (valid git branch name without spaces or '..');
    in multi-repo projects, `repo` says which repo it applies to. "inherit" removes it.
    `size_baseline`: repository-relative path to the size-ratchet baseline file (no '..' or wildcards), compared on
    `update_task(..., "in_review")`; in multi-repo projects, `repo` says which repo it applies to. "inherit" removes it.
    `premortem`: on | off, for the whole project: with `on`, project_instructions returns the pre-mortem text for the
    Claude project instructions and a section for CLAUDE.md/AGENTS.md (ratifact does not edit those files). "inherit"
    removes it (unset means off). Set it only as the user asks."""
    nombre, ruta, pruebas, repositorio, redetectar, integraciones = name, path, tests, repo, redetect, integrations
    modelos = models

    def f():
        proyectos = _proyectos()
        if nombre not in proyectos:
            raise ErrorMemoria(f"Project '{nombre}' is not registered."
                               f"{_pista_nombre(_sugerencia_nombre(nombre, proyectos), proyectos)}")
        if not (ruta.strip() or pruebas.strip() or repositorio.strip() or redetectar or integraciones.strip()
                or modelos.strip() or delegation.strip() or main_branch.strip() or size_baseline.strip()
                or premortem.strip()):
            raise ErrorMemoria("Nothing to update: give `path`, `tests`, `repo`, `redetect=True`, "
                               "`integrations`, `models`, `delegation`, `main_branch`, `size_baseline` or "
                               "`premortem`.")
        validar_repo_con_opciones(repositorio, path=ruta, integrations=integraciones, models=modelos,
                                  delegation=delegation, premortem=premortem, tests=pruebas, redetect=redetectar,
                                  main_branch=main_branch, size_baseline=size_baseline)
        politica = _delegacion.validar_proyecto(delegation) if delegation.strip() else ""
        rama = _linea_base.validar_rama(main_branch) if main_branch.strip() else ""
        base = _linea_base.validar_ruta_base(size_baseline) if size_baseline.strip() else ""
        premortem_v = validar_premortem(premortem, heredar=True) if premortem.strip() else ""
        if redetectar and pruebas.strip():
            raise ErrorMemoria("`redetect` and `tests` are incompatible: asking to redetect the command and giving "
                               "it at the same time makes no sense; use one of them.")

        cambios = []
        raiz = None
        if ruta.strip():
            mem = _mem(nombre)
            anterior = _valor(proyectos[nombre], "ruta")
            raiz = _validar_ruta_proyecto(ruta.strip(), mem)
            proyectos[nombre][_clave_escritura(proyectos[nombre], "ruta")] = str(raiz)
            cambios.append(f"path: {anterior} → {raiz}")

        quiere_pruebas = bool(pruebas.strip() or redetectar or (repositorio.strip() and not (rama or base)))
        if quiere_pruebas:
            raiz = raiz or _raiz(nombre)
            cambios.append(_actualizar_pruebas(proyectos[nombre], raiz, pruebas, repositorio.strip()))

        if rama or base:
            raiz = raiz or _raiz(nombre)
            cambios += _actualizar_opciones_repo(proyectos[nombre], raiz, repositorio.strip(), rama, base)

        if ruta.strip():
            pruebas_final = _valor(proyectos[nombre], "pruebas", "")
            if isinstance(pruebas_final, dict):
                vigentes = _repos_de(raiz)
                huerfanas = sorted(k for k in pruebas_final if k not in vigentes)
                if huerfanas:
                    cambios.append(f"⚠ orphan tests (no repo under the new path): {', '.join(huerfanas)}; "
                                   f"use update_project('{nombre}', redetect=True) to regenerate them.")

        if integraciones.strip():
            clave = _clave_escritura(proyectos[nombre], "integraciones")
            nuevas, descripcion = _parsear_integraciones(integraciones, _valor(proyectos[nombre], "integraciones"))
            if nuevas:
                proyectos[nombre][clave] = nuevas
            else:
                proyectos[nombre].pop(clave, None)
            cambios.append(f"integrations: {descripcion}")

        if modelos.strip():
            nuevos, descripcion = _modelos.parsear(modelos, proyectos[nombre].get(_modelos.CLAVE))
            if nuevos:
                proyectos[nombre][_modelos.CLAVE] = nuevos
            else:
                proyectos[nombre].pop(_modelos.CLAVE, None)
            cambios.append(f"models: {descripcion}")

        if politica:
            cambios.append(_delegacion.aplicar_proyecto(proyectos[nombre], politica))

        nota = nota_premortem(nombre, proyectos[nombre], premortem_v)
        if premortem_v:
            cambios.append(aplicar_premortem(proyectos[nombre], premortem_v))

        _escribir_atomico(CONFIG, json.dumps(proyectos, indent=2, ensure_ascii=False) + "\n")
        mensaje = f"'{nombre}' updated:\n" + "\n".join(f"- {c}" for c in cambios)
        if quiere_pruebas:
            mensaje += ("\n\nUpdated block for CLAUDE.md/AGENTS.md (replaces the previous one):\n\n"
                        f"```\n{PLANTILLA_AGENTES.format(proyecto=nombre)}{_linea_pruebas(nombre)}\n```")
        return mensaje + nota
    return _ejecutar(f)
