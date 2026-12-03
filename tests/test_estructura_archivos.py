"""Aviso de archivos de código grandes en create_task y aviso de la línea `Structure:` en update_task(in_review)."""
import subprocess
from pathlib import Path

import pytest

from conftest import crear_repo

AVISO = ("⚠ Large file: {ruta} has {n} lines (threshold 500). Before running the task, decide with the user: add a "
         "no-growth acceptance criterion with amend_task, or plan a refactor task first.")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _escribir(repo: Path, ruta: str, lineas: int) -> None:
    destino = repo / ruta
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("x = 1\n" * lineas)


def _commit(repo: Path, msg="c") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)


@pytest.fixture
def est(srv):
    from ratifact import estructura
    return estructura


def _crear(srv, files="", **kw):
    return srv.create_task(project="demo", title="Algo", goal="o", acceptance_criteria="c", files=files, **kw)


# ───────────────────────── interpretación de `files` ─────────────────────────

def test_rutas_interpreta_separadores_comillas_y_parentesis(est):
    texto = "`a/b.py` (nuevo), c.ts; d/e.java\nf.go (grande, viejo)\n  "
    assert est._rutas(texto) == ["a/b.py", "c.ts", "d/e.java", "f.go"]


def test_rutas_descarta_lo_que_no_aplica(est):
    texto = "../x.py, a/../../y.py, /abs/z.py, src/*.py, README, notes.txt, schema.sql, ok.PY, ok.py"
    assert est._rutas(texto) == ["ok.PY", "ok.py"]


def test_sql_no_es_codigo(est):
    assert ".sql" not in est.EXTENSIONES_CODIGO and est.UMBRAL_LINEAS == 500
    assert {".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".vue", ".html", ".css", ".scss",
            ".go"} <= est.EXTENSIONES_CODIGO


def test_symlink_que_sale_de_la_raiz_se_ignora(srv, proyecto, est):
    fuera = proyecto["repo"].parent / "fuera.py"
    fuera.write_text("x = 1\n" * 600)
    (proyecto["repo"] / "enlace.py").symlink_to(fuera)
    assert est.archivos_grandes("demo", "", "enlace.py") == []


# ───────────────────────── conteo ─────────────────────────

def test_cuenta_en_main_sin_tocar_el_arbol(srv, proyecto, est):
    repo = proyecto["repo"]
    _escribir(repo, "big.py", 600)
    _commit(repo)
    _git(repo, "checkout", "-q", "-b", "trabajo")
    _escribir(repo, "big.py", 10)            # la rama de trabajo lo achica; main sigue con 600
    _commit(repo)
    assert est.archivos_grandes("demo", "", "big.py") == [("big.py", 600)]
    actual = subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], capture_output=True, text=True)
    assert actual.stdout.strip() == "trabajo"


def test_master_como_alternativa(srv, entorno, est):
    repo = entorno["base"] / "maestro" / "codigo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    _escribir(repo, "big.py", 700)
    _commit(repo)
    salida = srv.register_project(name="maestro", path=str(repo))
    assert not salida.startswith("ERROR"), salida
    _escribir(repo, "big.py", 10)            # sin commitear: si leyera el disco no avisaría
    assert est.archivos_grandes("maestro", "", "big.py") == [("big.py", 700)]


def test_cae_a_disco_si_no_esta_en_main_o_no_es_repo(srv, proyecto, entorno, est):
    _escribir(proyecto["repo"], "sin_commit.py", 520)      # no está en main
    assert est.archivos_grandes("demo", "", "sin_commit.py") == [("sin_commit.py", 520)]
    carpeta = entorno["base"] / "plano"
    _escribir(carpeta, "g.py", 510)
    srv.register_project(name="plano", path=str(carpeta))
    assert est.archivos_grandes("plano", "", "g.py") == [("g.py", 510)]


def test_umbral_exacto_no_avisa_y_archivo_nuevo_tampoco(srv, proyecto, est):
    _escribir(proyecto["repo"], "justo.py", 500)
    assert est.archivos_grandes("demo", "", "justo.py, nuevo.py (nuevo)") == []


# ───────────────────────── create_task ─────────────────────────

def test_create_task_avisa_con_el_texto_exacto(srv, proyecto):
    _escribir(proyecto["repo"], "app/big.py", 650)
    _commit(proyecto["repo"])
    salida = _crear(srv, "`app/big.py`, nuevo.py (nuevo)")
    assert salida.splitlines()[-1] == AVISO.format(ruta="app/big.py", n=650)
    assert salida.count("Large file") == 1 and "T-001 created" in salida
    assert next((proyecto["mem"] / "tasks").glob("T-001*.md")).exists()


def test_tarea_identica_con_o_sin_aviso(srv, proyecto):
    repo = proyecto["repo"]
    _escribir(repo, "big.py", 650)
    _commit(repo)
    con = srv.create_task(project="demo", title="Igual A", goal="o", acceptance_criteria="c", files="big.py")
    assert "Large file" in con
    _escribir(repo, "big.py", 10)
    _commit(repo)
    sin = srv.create_task(project="demo", title="Igual B", goal="o", acceptance_criteria="c", files="big.py")
    assert "Large file" not in sin

    def cuerpo(id_, titulo):
        texto = next((proyecto["mem"] / "tasks").glob(f"{id_}-*.md")).read_bytes()
        return texto.split(b"---", 2)[2].replace(id_.encode(), b"ID").replace(titulo.encode(), b"TITLE")
    assert cuerpo("T-001", "Igual A") == cuerpo("T-002", "Igual B")


def test_proyecto_sin_ruta_valida_no_rompe(srv, proyecto, est):
    assert est.archivos_grandes("no-existe", "", "big.py") == []
    assert est.archivos_grandes("demo", "no-hay-repo", "big.py") == []


def test_create_task_ignora_fallo_de_la_funcion(srv, proyecto, monkeypatch):
    import ratifact.herramientas.tareas as tareas

    def falla(*a):
        raise RuntimeError("boom")
    monkeypatch.setattr(tareas._estructura, "archivos_grandes", falla)
    salida = _crear(srv, "x.py")
    assert salida.startswith("T-001 created") and "Large file" not in salida


def test_multi_repo_usa_la_raiz_del_repo(srv, entorno):
    raiz = entorno["base"] / "mono"
    back = crear_repo(raiz / "backend")
    front = crear_repo(raiz / "frontend")
    _escribir(back, "src/big.py", 800)
    _commit(back)
    _escribir(front, "src/big.py", 20)
    _commit(front)
    srv.register_project(name="mono", path=str(raiz))
    en_back = srv.create_task(project="mono", title="A", goal="o", acceptance_criteria="c", files="src/big.py",
                              repo="backend")
    en_front = srv.create_task(project="mono", title="B", goal="o", acceptance_criteria="c", files="src/big.py",
                               repo="frontend")
    assert AVISO.format(ruta="src/big.py", n=800) in en_back
    assert "Large file" not in en_front


def test_descripcion_de_create_task_menciona_el_aviso(srv):
    import asyncio
    herramientas = asyncio.run(srv.mcp.list_tools())
    desc = next(t.description for t in herramientas if t.name == "create_task")
    assert "more than 500 lines" in desc


# ───────────────────────── update_task: línea Structure ─────────────────────────

def _en_revision(srv, resultado, previo=""):
    srv.create_task(project="demo", title="Algo", goal="o", acceptance_criteria="c")
    srv.update_project(name="demo", delegation="off")
    srv.update_task(project="demo", id="T-001", status="in_progress")
    if previo:
        srv.update_task(project="demo", id="T-001", status="in_review", result=previo)
    return srv.update_task(project="demo", id="T-001", status="in_review", result=resultado)


def test_in_review_sin_structure_avisa_y_cambia_el_estado(srv, proyecto):
    salida = _en_revision(srv, "hecho")
    assert "⚠ The result has no `Structure:` line" in salida and salida.startswith("T-001 → in_review")
    assert "status: in_review" in next((proyecto["mem"] / "tasks").glob("T-001*.md")).read_text()


@pytest.mark.parametrize("linea", ["Structure: none", "Structure: 1 finding(s) — big.py had 600 lines, +3 added"])
def test_in_review_con_structure_no_avisa(srv, proyecto, linea):
    assert "Structure" not in _en_revision(srv, f"hecho\n{linea}")


def test_correccion_solo_workers_no_avisa_structure(srv, proyecto):
    srv.create_task(project="demo", title="Algo", goal="o", acceptance_criteria="c")
    srv.update_task(project="demo", id="T-001", status="in_progress")
    srv.update_task(project="demo", id="T-001", status="in_review",
                    result="hecho\nStructure: none\nWorkers: none — reason: x")
    salida = srv.update_task(project="demo", id="T-001", status="in_review", result="Workers: none — reason: y")
    assert "Workers line replaced" in salida and "Structure" not in salida


def test_description_de_update_task_menciona_structure(srv):
    import asyncio
    herramientas = asyncio.run(srv.mcp.list_tools())
    assert "`Structure:`" in next(t.description for t in herramientas if t.name == "update_task")


# ───────────────────────── main_branch configurado ─────────────────────────

def test_cuenta_en_main_branch_configurada_sin_tocar_el_arbol(srv, entorno):
    repo = entorno["base"] / "erp_prod" / "codigo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "prod")
    _escribir(repo, "big.py", 620)
    _commit(repo, "en prod")
    _git(repo, "checkout", "-q", "-b", "trabajo")
    _escribir(repo, "big.py", 20)
    _commit(repo, "achicado en trabajo")
    _escribir(repo, "big.py", 15)            # cambio sin commit en el árbol de trabajo

    assert not srv.register_project(name="erp_prod", path=str(repo)).startswith("ERROR")
    assert not srv.update_project(name="erp_prod", main_branch="prod").startswith("ERROR")

    salida = srv.create_task(project="erp_prod", title="Cambio", goal="o", acceptance_criteria="c", files="big.py")
    assert AVISO.format(ruta="big.py", n=620) in salida
    actual = subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], capture_output=True, text=True)
    assert actual.stdout.strip() == "trabajo"


def test_main_branch_configurada_en_multirepo(srv, entorno):
    raiz = entorno["base"] / "mono_prod"
    back = raiz / "backend"
    back.mkdir(parents=True)
    _git(back, "init", "-q", "-b", "prod")
    _escribir(back, "src/big.py", 610)
    _commit(back, "en prod")
    _git(back, "checkout", "-q", "-b", "dev")
    _escribir(back, "src/big.py", 10)
    _commit(back, "en dev")
    crear_repo(raiz / "frontend")

    assert not srv.register_project(name="mono_prod", path=str(raiz)).startswith("ERROR")
    assert not srv.update_project(name="mono_prod", repo="backend", main_branch="prod").startswith("ERROR")
    salida = srv.create_task(project="mono_prod", title="A", goal="o", acceptance_criteria="c",
                             files="src/big.py", repo="backend")
    assert AVISO.format(ruta="src/big.py", n=610) in salida
