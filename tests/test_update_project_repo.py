"""`update_project`: error claro cuando `repo` llega con opciones de todo el proyecto, sin tocar `projects.json`
ni el comando de pruebas personalizado. Incluye textos fijos capturados en main (6863fcb) para el uso normal."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from conftest import crear_repo

_BLOQUE_MULTI = (
    "\n\nUpdated block for CLAUDE.md/AGENTS.md (replaces the previous one):\n\n"
    "```\n"
    "## Project memory (read first)\n"
    "This repository uses the `ratifact` MCP server with project `multi`. Before working, call\n"
    '`get_context("multi")`. Only **accepted** decisions are rules; proposals are not implemented without the\n'
    "user's confirmation. Code tasks run with `/run-task T-NNN` (in Codex: `$run-task T-NNN`).\n"
    "Decisions, pending items and tasks live in `ratifact`; on a contradiction with another memory, the\n"
    "accepted decision wins.\n"
    "A worker delegated by `/run-task` does not call `get_context` or `read_document` on the task: its brief is its context.\n"
    "Test commands per repository:\n"
    "- `api/`: `{cmd_api}`\n"
    "- `web/`: `go test ./...`\n"
    "```"
)

_NOTA_PREMORTEM = (
    '\n\nPre-mortem: now call project_instructions("{nombre}"), have the user paste the Claude project '
    "instructions again, and add the pre-mortem section to the CLAUDE.md/AGENTS.md files they want "
    "(ratifact does not edit those files)."
)


def _entrada_base(nombre: str, ruta: str, pruebas) -> dict:
    return {
        "path": ruta,
        "memory": f"{{BASE}}/.ratifact/{nombre}",
        "writable": [".project", "docs"],
        "tests": pruebas,
    }


# Respuestas y entradas de projects.json obtenidas al ejecutar main (6863fcb) sin cambios.
ESPERADOS_REPO_NORMAL = {
    "repo_solo": (
        {"repo": "api"},
        "'multi' updated:\n- tests `api/`: `python -m pytest -q` (detected)"
        + _BLOQUE_MULTI.format(cmd_api="python -m pytest -q"),
        _entrada_base("multi", "{BASE}/multi", {"api": "python -m pytest -q", "web": "go test ./..."}),
    ),
    "repo_tests": (
        {"repo": "api", "tests": "pytest -k fast"},
        "'multi' updated:\n- tests `api/`: `pytest -k fast`"
        + _BLOQUE_MULTI.format(cmd_api="pytest -k fast"),
        _entrada_base("multi", "{BASE}/multi", {"api": "pytest -k fast", "web": "go test ./..."}),
    ),
    "repo_redetect": (
        {"repo": "api", "redetect": True},
        "'multi' updated:\n- tests `api/`: `python -m pytest -q` (detected)"
        + _BLOQUE_MULTI.format(cmd_api="python -m pytest -q"),
        _entrada_base("multi", "{BASE}/multi", {"api": "python -m pytest -q", "web": "go test ./..."}),
    ),
    "repo_main_branch": (
        {"repo": "api", "main_branch": "prod"},
        "'multi' updated:\n- main_branch (`api/`): prod",
        {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
         "main_branch": {"api": "prod"}},
    ),
    "repo_size_baseline": (
        {"repo": "api", "size_baseline": "metrics/base.tsv"},
        "'multi' updated:\n- size_baseline (`api/`): metrics/base.tsv",
        {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
         "size_baseline": {"api": "metrics/base.tsv"}},
    ),
    "repo_rama_y_base": (
        {"repo": "api", "main_branch": "prod", "size_baseline": "metrics/base.tsv"},
        "'multi' updated:\n- main_branch (`api/`): prod\n- size_baseline (`api/`): metrics/base.tsv",
        {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
         "main_branch": {"api": "prod"}, "size_baseline": {"api": "metrics/base.tsv"}},
    ),
}

ESPERADOS_GLOBALES = {
    "uno": {
        "premortem": (
            "'uno' updated:\n- premortem: on" + _NOTA_PREMORTEM.format(nombre="uno"),
            {**_entrada_base("uno", "{BASE}/uno/codigo", "make check"), "premortem": "on"},
        ),
        "delegation": (
            "'uno' updated:\n- delegation: off",
            {**_entrada_base("uno", "{BASE}/uno/codigo", "make check"), "delegation": "off"},
        ),
        "models": (
            "'uno' updated:\n- models: write=sonnet",
            {**_entrada_base("uno", "{BASE}/uno/codigo", "make check"), "models": {"write": "sonnet"}},
        ),
        "integrations": (
            "'uno' updated:\n- integrations: codegraph=off",
            {**_entrada_base("uno", "{BASE}/uno/codigo", "make check"), "integrations": {"codegraph": "off"}},
        ),
        "path": (
            "'uno' updated:\n- path: {BASE}/uno/codigo → {BASE}/uno_movido",
            _entrada_base("uno", "{BASE}/uno_movido", "make check"),
        ),
    },
    "multi": {
        "premortem": (
            "'multi' updated:\n- premortem: on" + _NOTA_PREMORTEM.format(nombre="multi"),
            {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
             "premortem": "on"},
        ),
        "delegation": (
            "'multi' updated:\n- delegation: off",
            {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
             "delegation": "off"},
        ),
        "models": (
            "'multi' updated:\n- models: write=sonnet",
            {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
             "models": {"write": "sonnet"}},
        ),
        "integrations": (
            "'multi' updated:\n- integrations: codegraph=off",
            {**_entrada_base("multi", "{BASE}/multi", {"api": "pytest -x", "web": "go test ./..."}),
             "integrations": {"codegraph": "off"}},
        ),
        "path": (
            "'multi' updated:\n- path: {BASE}/multi → {BASE}/multi_movido",
            _entrada_base("multi", "{BASE}/multi_movido", {"api": "pytest -x", "web": "go test ./..."}),
        ),
    },
}


@pytest.fixture
def multi_custom(srv, entorno):
    raiz = entorno["base"] / "multi"
    (crear_repo(raiz / "api") / "pyproject.toml").write_text("")
    (crear_repo(raiz / "web") / "go.mod").write_text("module web\n")
    assert not srv.register_project(name="multi", path=str(raiz)).startswith("ERROR")
    assert not srv.update_project(name="multi", repo="api", tests="pytest -x").startswith("ERROR")
    movido = entorno["base"] / "multi_movido"
    shutil.copytree(raiz, movido)
    return {
        "raiz": raiz,
        "movido": movido,
        "cfg": Path(entorno["env"]["RATIFACT_CONFIG"]),
        "base": str(entorno["base"].resolve()),
    }


@pytest.fixture
def uno_custom(srv, entorno):
    raiz = crear_repo(entorno["base"] / "uno" / "codigo")
    assert not srv.register_project(name="uno", path=str(raiz), tests="make check").startswith("ERROR")
    movido = crear_repo(entorno["base"] / "uno_movido")
    return {
        "raiz": raiz,
        "movido": movido,
        "cfg": Path(entorno["env"]["RATIFACT_CONFIG"]),
        "base": str(entorno["base"].resolve()),
    }


@pytest.fixture
def multi_ambos_custom(multi_custom, srv):
    assert not srv.update_project(name="multi", repo="web", tests="go test -v ./...").startswith("ERROR")
    return multi_custom


def _valor_global(opcion: str, movido: Path) -> str:
    return {
        "premortem": "on",
        "delegation": "off",
        "models": "write=sonnet",
        "integrations": "codegraph=off",
        "path": str(movido),
    }[opcion]


# ───────────────────────── criterios 1, 3 y 4: repo con cada opción de todo el proyecto ─────────────────────────

@pytest.mark.parametrize("opcion", ["premortem", "delegation", "models", "integrations", "path"])
def test_repo_con_opcion_de_todo_el_proyecto_da_error_sin_tocar_nada(srv, multi_custom, opcion):
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()
    salida = srv.update_project(name="multi", repo="api", **{opcion: _valor_global(opcion, multi_custom["movido"])})
    assert salida == (
        f"ERROR: `repo` cannot be used with `{opcion}`: it applies to the whole project. "
        "Repeat the call without `repo`."
    )
    assert cfg.read_bytes() == antes
    assert json.loads(cfg.read_text(encoding="utf-8"))["multi"]["tests"]["api"] == "pytest -x"


# ───────────────────────── criterios 2, 3 y 12-13: mixtas (repo + global + opción por repo) ─────────────────────────

@pytest.mark.parametrize("extras, opcion_global, esperado", [
    (
        {"tests": "pytest -k fast"},
        "delegation",
        "ERROR: `repo` cannot be used with `delegation`: it applies to the whole project. "
        "Make two calls: one with `repo` and `tests`; another without `repo` with `delegation`.",
    ),
    (
        {"redetect": True},
        "premortem",
        "ERROR: `repo` cannot be used with `premortem`: it applies to the whole project. "
        "Make two calls: one with `repo` and `redetect`; another without `repo` with `premortem`.",
    ),
    (
        {"main_branch": "prod"},
        "models",
        "ERROR: `repo` cannot be used with `models`: it applies to the whole project. "
        "Make two calls: one with `repo` and `main_branch`; another without `repo` with `models`.",
    ),
    (
        {"size_baseline": "metrics/base.tsv"},
        "integrations",
        "ERROR: `repo` cannot be used with `integrations`: it applies to the whole project. "
        "Make two calls: one with `repo` and `size_baseline`; another without `repo` with `integrations`.",
    ),
    (
        {"main_branch": "prod", "size_baseline": "metrics/base.tsv"},
        "path",
        "ERROR: `repo` cannot be used with `path`: it applies to the whole project. "
        "Make two calls: one with `repo` and `main_branch`, `size_baseline`; another without `repo` with `path`.",
    ),
], ids=["tests+delegation", "redetect+premortem", "main_branch+models", "size_baseline+integrations", "ambas+path"])
def test_repo_con_opcion_global_y_opcion_valida_rechaza_y_no_aplica_nada(
    srv, multi_custom, extras, opcion_global, esperado,
):
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()
    kwargs = {"repo": "api", **extras, opcion_global: _valor_global(opcion_global, multi_custom["movido"])}
    salida = srv.update_project(name="multi", **kwargs)
    assert salida == esperado
    assert "Repeat the call without `repo`" not in salida
    assert cfg.read_bytes() == antes


# ───────────────────────── criterios 4 y 11: texto exacto solo opciones globales ─────────────────────────

def test_mensaje_exacto_para_una_y_varias_opciones_globales(srv, multi_custom):
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()

    una = srv.update_project(name="multi", repo="api", delegation="off")
    assert una == (
        "ERROR: `repo` cannot be used with `delegation`: it applies to the whole project. "
        "Repeat the call without `repo`."
    )

    varias = srv.update_project(name="multi", repo="api", models="write=sonnet", premortem="on")
    assert varias == (
        "ERROR: `repo` cannot be used with `models`, `premortem`: they apply to the whole project. "
        "Repeat the call without `repo`."
    )

    todas = srv.update_project(
        name="multi", repo="api",
        path=str(multi_custom["movido"]), integrations="codegraph=off",
        models="write=sonnet", delegation="off", premortem="on",
    )
    assert todas == (
        "ERROR: `repo` cannot be used with `path`, `integrations`, `models`, `delegation`, `premortem`: "
        "they apply to the whole project. Repeat the call without `repo`."
    )
    assert cfg.read_bytes() == antes


# ───────────────────────── criterio 13: texto exacto mixto con varias opciones en ambos grupos ─────────────────────────

def test_mensaje_exacto_mixto_con_varias_opciones_en_ambos_grupos(srv, multi_custom):
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()

    varias = srv.update_project(
        name="multi", repo="api",
        main_branch="prod", size_baseline="metrics/base.tsv",
        models="write=sonnet", premortem="on",
    )
    assert varias == (
        "ERROR: `repo` cannot be used with `models`, `premortem`: they apply to the whole project. "
        "Make two calls: one with `repo` and `main_branch`, `size_baseline`; "
        "another without `repo` with `models`, `premortem`."
    )
    assert "Repeat the call without `repo`" not in varias

    todas = srv.update_project(
        name="multi", repo="api",
        tests="pytest -k x", main_branch="prod",
        path=str(multi_custom["movido"]), integrations="codegraph=off",
        models="write=sonnet", delegation="off", premortem="on",
    )
    assert todas == (
        "ERROR: `repo` cannot be used with `path`, `integrations`, `models`, `delegation`, `premortem`: "
        "they apply to the whole project. "
        "Make two calls: one with `repo` and `tests`, `main_branch`; "
        "another without `repo` with `path`, `integrations`, `models`, `delegation`, `premortem`."
    )
    assert cfg.read_bytes() == antes


# ───────────────────────── criterio 14: seguir las dos llamadas del mensaje mixto ─────────────────────────

@pytest.mark.parametrize("llamada_repo, opcion_global, cmd_api_final, clave_extra, valor_extra", [
    ({"tests": "pytest -k fast"}, "delegation", "pytest -k fast", "delegation", "off"),
    ({"redetect": True}, "premortem", "python -m pytest -q", "premortem", "on"),
    ({"main_branch": "prod"}, "models", "pytest -x", "models", {"write": "sonnet"}),
    ({"size_baseline": "metrics/base.tsv"}, "integrations", "pytest -x", "integrations", {"codegraph": "off"}),
], ids=["tests", "redetect", "main_branch", "size_baseline"])
def test_dos_llamadas_de_mensaje_mixto_guardan_y_conservan_comandos(
    srv, multi_ambos_custom, llamada_repo, opcion_global, cmd_api_final, clave_extra, valor_extra,
):
    cfg = multi_ambos_custom["cfg"]
    valor_glob = _valor_global(opcion_global, multi_ambos_custom["movido"])
    antes = cfg.read_bytes()

    mixta = srv.update_project(name="multi", repo="api", **llamada_repo, **{opcion_global: valor_glob})
    assert mixta.startswith("ERROR:") and "Make two calls:" in mixta
    assert cfg.read_bytes() == antes

    r1 = srv.update_project(name="multi", repo="api", **llamada_repo)
    r2 = srv.update_project(name="multi", **{opcion_global: valor_glob})
    assert not r1.startswith("ERROR")
    assert not r2.startswith("ERROR")

    datos = json.loads(cfg.read_text(encoding="utf-8"))["multi"]
    assert datos[clave_extra] == valor_extra
    assert datos["tests"]["api"] == cmd_api_final
    assert datos["tests"]["web"] == "go test -v ./..."
    if "main_branch" in llamada_repo:
        assert datos["main_branch"] == {"api": "prod"}
    if "size_baseline" in llamada_repo:
        assert datos["size_baseline"] == {"api": "metrics/base.tsv"}


def test_repo_con_opcion_global_en_un_solo_repo_tambien_da_error(srv, uno_custom):
    cfg = uno_custom["cfg"]
    antes = cfg.read_bytes()
    salida = srv.update_project(name="uno", repo="codigo", delegation="off")
    assert salida == (
        "ERROR: `repo` cannot be used with `delegation`: it applies to the whole project. "
        "Repeat the call without `repo`."
    )
    assert cfg.read_bytes() == antes


# ───────────────────────── criterio 5: uso normal con repo igual que 6863fcb ─────────────────────────

@pytest.mark.parametrize("caso", list(ESPERADOS_REPO_NORMAL))
def test_uso_normal_con_repo_identico_a_main(srv, multi_custom, caso):
    kwargs, texto_esperado, entrada_esperada = ESPERADOS_REPO_NORMAL[caso]
    salida = srv.update_project(name="multi", **kwargs)
    assert salida == texto_esperado
    datos = json.loads(multi_custom["cfg"].read_text(encoding="utf-8"))["multi"]
    esperada = json.loads(json.dumps(entrada_esperada).replace("{BASE}", multi_custom["base"]))
    assert datos == esperada
    if caso in ("repo_main_branch", "repo_size_baseline", "repo_rama_y_base"):
        assert datos["tests"]["api"] == "pytest -x"


# ───────────────────────── criterio 6: opciones globales sin repo (uno y varios repos) ─────────────────────────

@pytest.mark.parametrize("opcion", ["premortem", "delegation", "models", "integrations", "path"])
def test_opciones_globales_sin_repo_en_un_repo_identico_a_main(srv, uno_custom, opcion):
    salida = srv.update_project(name="uno", **{opcion: _valor_global(opcion, uno_custom["movido"])})
    texto_esperado, entrada_esperada = ESPERADOS_GLOBALES["uno"][opcion]
    assert salida == texto_esperado.replace("{BASE}", uno_custom["base"])
    datos = json.loads(uno_custom["cfg"].read_text(encoding="utf-8"))["uno"]
    esperada = json.loads(json.dumps(entrada_esperada).replace("{BASE}", uno_custom["base"]))
    assert datos == esperada
    assert datos["tests"] == "make check"


@pytest.mark.parametrize("opcion", ["premortem", "delegation", "models", "integrations", "path"])
def test_opciones_globales_sin_repo_en_varios_repos_identico_a_main(srv, multi_custom, opcion):
    salida = srv.update_project(name="multi", **{opcion: _valor_global(opcion, multi_custom["movido"])})
    texto_esperado, entrada_esperada = ESPERADOS_GLOBALES["multi"][opcion]
    assert salida == texto_esperado.replace("{BASE}", multi_custom["base"])
    datos = json.loads(multi_custom["cfg"].read_text(encoding="utf-8"))["multi"]
    esperada = json.loads(json.dumps(entrada_esperada).replace("{BASE}", multi_custom["base"]))
    assert datos == esperada
    assert datos["tests"] == {"api": "pytest -x", "web": "go test ./..."}


# ───────────────────────── criterio 7: errores previos y precedencia al coincidir ─────────────────────────

def test_errores_existentes_se_conservan(srv, multi_custom):
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()

    assert srv.update_project(name="no-existe", delegation="off").startswith("ERROR: Project 'no-existe' is not registered.")
    assert srv.update_project(name="multi").startswith("ERROR: Nothing to update:")
    assert srv.update_project(name="multi", delegation="malo").startswith("ERROR: Invalid `delegation`")
    assert srv.update_project(name="multi", repo="api", main_branch="con espacios").startswith("ERROR: Invalid `main_branch`")
    assert srv.update_project(name="multi", repo="nada").startswith("ERROR: 'nada' is not a repository of the project.")
    assert srv.update_project(name="multi", repo="api", redetect=True, tests="pytest").startswith(
        "ERROR: `redetect` and `tests` are incompatible:"
    )
    assert cfg.read_bytes() == antes


def test_precedencia_cuando_coinciden_varios_errores(srv, multi_custom):
    """Orden: proyecto no registrado > sin opciones > repo con opción global > valor inválido > redetect+tests > repo inexistente."""
    cfg = multi_custom["cfg"]
    antes = cfg.read_bytes()

    # 1. Proyecto no registrado gana frente a repo + opción global
    s1 = srv.update_project(name="no-existe", repo="api", delegation="off")
    assert s1.startswith("ERROR: Project 'no-existe' is not registered.")

    # 2. repo + opción global gana frente a valor inválido, redetect+tests y repo inexistente
    s2 = srv.update_project(name="multi", repo="api", delegation="malo", main_branch="con espacios")
    assert s2 == (
        "ERROR: `repo` cannot be used with `delegation`: it applies to the whole project. "
        "Make two calls: one with `repo` and `main_branch`; another without `repo` with `delegation`."
    )
    s3 = srv.update_project(name="multi", repo="api", redetect=True, tests="pytest", premortem="on")
    assert s3 == (
        "ERROR: `repo` cannot be used with `premortem`: it applies to the whole project. "
        "Make two calls: one with `repo` and `tests`, `redetect`; another without `repo` with `premortem`."
    )
    s4 = srv.update_project(name="multi", repo="nada", delegation="off")
    assert s4 == (
        "ERROR: `repo` cannot be used with `delegation`: it applies to the whole project. "
        "Repeat the call without `repo`."
    )

    # 3. Sin opción global, se mantiene la precedencia previa: valor inválido > redetect+tests > repo inexistente
    s5 = srv.update_project(name="multi", delegation="malo", redetect=True, tests="pytest")
    assert s5.startswith("ERROR: Invalid `delegation`")
    s6 = srv.update_project(name="multi", repo="nada", redetect=True, tests="pytest")
    assert s6.startswith("ERROR: `redetect` and `tests` are incompatible:")

    assert cfg.read_bytes() == antes


# ───────────────────────── criterio 8: descripción de update_project ─────────────────────────

def test_descripcion_update_project_indica_opciones_admitidas_con_repo(srv):
    doc = srv.update_project.__doc__ or ""
    assert "`repo`:" in doc
    for opt in ("`tests`", "`redetect`", "`main_branch`", "`size_baseline`"):
        assert opt in doc
    for opt in ("`path`", "`integrations`", "`models`", "`delegation`", "`premortem`"):
        assert opt in doc
