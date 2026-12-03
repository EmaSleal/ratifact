"""Ayudantes de alta y actualización de proyectos: detección de pruebas, instrucciones y validación de rutas."""
from __future__ import annotations

import json
from pathlib import Path

from ratifact import linea_base as _linea_base
from ratifact.config import BASE_PROYECTOS, ErrorMemoria, _clave_escritura, _es_repo, _proyectos, _repos, _repos_de, _valor
from ratifact.plantillas import PLANTILLA_AGENTES, PLANTILLA_INSTRUCCIONES


def _detectar_pruebas(ruta: Path) -> str:
    """Propone el comando de pruebas según los archivos del proyecto. Vacío si no reconoce nada."""
    def hay(*nombres):
        return any((ruta / n).exists() for n in nombres)
    if hay("pom.xml"):
        return "./mvnw test" if hay("mvnw") else "mvn test"
    if hay("build.gradle", "build.gradle.kts"):
        return "./gradlew test" if hay("gradlew") else "gradle test"
    if hay("package.json"):
        try:
            if "test" not in json.loads((ruta / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
                return ""
        except (ValueError, OSError):
            return ""
        return "pnpm test" if hay("pnpm-lock.yaml") else "yarn test" if hay("yarn.lock") else "npm test"
    if hay("project.godot"):
        runners = sorted(p.name for p in (ruta / "tests").glob("run_tests*.gd")) if hay("tests") else []
        return " && ".join(f"godot --headless --path . -s res://tests/{r}" for r in runners)
    if hay("Cargo.toml"):
        return "cargo test"
    if hay("go.mod"):
        return "go test ./..."
    if hay("pyproject.toml", "pytest.ini", "setup.cfg", "tests/conftest.py"):
        return "uv run pytest -q" if hay("uv.lock") else "python -m pytest -q"
    return ""


def _detectar_pruebas_proyecto(raiz: Path) -> str | dict:
    """Un comando para proyectos de un repo; un comando por repo en proyectos de varios repos."""
    if _es_repo(raiz) or _detectar_pruebas(raiz):
        return _detectar_pruebas(raiz)
    subrepos = sorted(d for d in raiz.iterdir() if d.is_dir() and _es_repo(d)) if raiz.is_dir() else []
    return {d.name: c for d in subrepos if (c := _detectar_pruebas(d))}


def _linea_pruebas(proyecto: str) -> str:
    cfg = _valor(_proyectos().get(proyecto, {}), "pruebas", "")
    if isinstance(cfg, dict) and cfg:
        return "\nTest commands per repository:\n" + "\n".join(f"- `{r}/`: `{c}`" for r, c in cfg.items())
    return (f"\nTest command (from the repository root): `{cfg}`" if cfg
            else "\nTest command: not configured (use update_project).")


def _instrucciones(proyecto: str) -> str:
    return (f"Instructions for project `{proyecto}`.\n\n"
            "1) Paste this into the Claude project instructions (Claude Desktop / claude.ai):\n\n"
            f"```\n{PLANTILLA_INSTRUCCIONES.format(proyecto=proyecto)}\n```\n\n"
            "2) Add this to the repository's CLAUDE.md (Claude Code) and AGENTS.md (Pi, Codex)"
            + (" — in a multi-repo project, in the root folder AND in each repo (Codex only reads AGENTS.md from the "
               "git repo root downwards)" if _repos(proyecto) else "") + ":\n\n"
            f"```\n{PLANTILLA_AGENTES.format(proyecto=proyecto)}{_linea_pruebas(proyecto)}\n```\n\n"
            "3) Once per machine, so that the clients run the `ratifact` server and `/run-task` exists in every "
            "project (Claude Desktop, Claude Code, Pi and Codex), run in a terminal:\n\n"
            "```\nratifact install          # shows the plan\nratifact install --apply  # does it, with backups\n```\n"
            "(It links the run-task skill from the installed package: the whole folder for Codex, which does not "
            "follow a SKILL.md linked as a file.)")


def _validar_ruta_proyecto(ruta: str, mem: Path, alta: bool = False) -> Path:
    """Valida una ruta de código candidata, para alta (registrar_proyecto) o corrección (actualizar_proyecto):
    debe quedar dentro de la carpeta de proyectos, ser una carpeta existente, y no contener la memoria (ADR-010).
    `alta=True` usa la redacción de registrar_proyecto para el choque con la memoria (todavía no hay memoria
    elegida, se puede omitir `memoria`); `alta=False` (actualizar_proyecto) usa la redacción de corrección
    (la memoria ya existe en otro lado y moverla no está soportado aquí)."""
    r = Path(ruta).expanduser().resolve()
    if r != BASE_PROYECTOS and BASE_PROYECTOS not in r.parents:
        raise ErrorMemoria(f"The path must be inside {BASE_PROYECTOS}.")
    if not r.is_dir():
        raise ErrorMemoria(f"Folder {r} does not exist.")
    if mem == r or r in mem.parents:
        if alta:
            raise ErrorMemoria("The memory cannot live inside the code repository "
                               "(it would be committed and published with the code); "
                               "omit `memory` to use .ratifact/<name>.")
        raise ErrorMemoria("The memory cannot live inside the code repository "
                           "(it would be committed and published with the code); "
                           "choose another path (moving an existing project's memory is not supported here).")
    return r


def _actualizar_pruebas(entrada: dict, raiz: Path, pruebas: str, repo_sel: str) -> str:
    """Actualiza el comando de pruebas del proyecto (o de `repo_sel` en multi-repo) y devuelve el cambio."""
    repos = _repos_de(raiz)
    actual = _valor(entrada, "pruebas", "")
    if repo_sel:
        if repo_sel not in repos:
            raise ErrorMemoria(f"'{repo_sel}' is not a repository of the project. "
                               f"Available: {', '.join(repos) or '(none)'}")
        cmd = pruebas.strip() or _detectar_pruebas(raiz / repo_sel)
        if not cmd:
            raise ErrorMemoria("Unrecognized repository type; give the command explicitly.")
        nuevo = dict(actual) if isinstance(actual, dict) else {}
        nuevo[repo_sel] = cmd
        descripcion = f"`{repo_sel}/`: `{cmd}`"
    else:
        if repos and pruebas.strip():
            raise ErrorMemoria(f"Multi-repo project: give `repo` ({', '.join(repos)}).")
        nuevo = pruebas.strip() or _detectar_pruebas_proyecto(raiz)
        if not nuevo:
            raise ErrorMemoria("Unrecognized project type; give the command explicitly.")
        descripcion = (", ".join(f"`{r}/`: `{c}`" for r, c in nuevo.items()) if isinstance(nuevo, dict)
                       else f"`{nuevo}`")
    entrada[_clave_escritura(entrada, "pruebas")] = nuevo
    return f"tests {descripcion}" + ("" if pruebas.strip() else " (detected)")


def _actualizar_opciones_repo(entrada: dict, raiz: Path, repo_sel: str, rama: str, base: str) -> list[str]:
    """Valida `repo_sel` y aplica `main_branch` y/o `size_baseline` en la entrada del proyecto."""
    repos = _repos_de(raiz)
    if repo_sel:
        if repo_sel not in repos:
            raise ErrorMemoria(f"'{repo_sel}' is not a repository of the project. "
                               f"Available: {', '.join(repos) or '(none)'}")
    elif repos:
        raise ErrorMemoria(f"Multi-repo project: give `repo` ({', '.join(repos)}).")
    cambios: list[str] = []
    if rama:
        cambios.append(_linea_base.aplicar_opcion_repo(entrada, _linea_base.CLAVE_RAMA, rama, repo_sel))
    if base:
        cambios.append(_linea_base.aplicar_opcion_repo(entrada, _linea_base.CLAVE_BASE, base, repo_sel))
    return cambios
