"""Línea Baseline en update_task(..., 'in_review'): comparación con git sin tocar el árbol de trabajo."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from conftest import RAIZ_REPO, crear_repo
from test_textos_sin_adr import sin_citas

RUTA_BASE = "src/test/resources/estructura/linea-base.tsv"


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return r.stdout.strip()


def _commit(repo: Path, msg: str = "c") -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _escribir(repo: Path, relativa: str, contenido: str) -> None:
    destino = repo / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido, encoding="utf-8")


def _crear_repo_prod(ruta: Path, baseline: str | None = None, ruta_base: str = RUTA_BASE) -> Path:
    ruta.mkdir(parents=True, exist_ok=True)
    _git(ruta, "init", "-q", "-b", "prod")
    _escribir(ruta, "README.md", "# demo\n")
    if baseline is not None:
        _escribir(ruta, ruta_base, baseline)
    _commit(ruta, "base en prod")
    return ruta


def _preparar(srv, entorno, baseline: str | None, *, ruta_base: str = RUTA_BASE, configurar: bool = True):
    repo = _crear_repo_prod(entorno["base"] / "erp" / "codigo", baseline, ruta_base)
    salida = srv.register_project(name="erp", path=str(repo))
    assert not salida.startswith("ERROR"), salida
    srv.update_project(name="erp", delegation="off")
    if configurar:
        up = srv.update_project(name="erp", main_branch="prod", size_baseline=ruta_base)
        assert not up.startswith("ERROR"), up
    srv.create_task(project="erp", title="Cambio", goal="g", acceptance_criteria="c")
    srv.update_task(project="erp", id="T-001", status="in_progress")
    tarea = next((entorno["base"] / ".ratifact" / "erp" / "tasks").glob("T-001*.md"))
    rama = next(l.split(": ", 1)[1] for l in tarea.read_text(encoding="utf-8").splitlines() if l.startswith("branch: "))
    _git(repo, "checkout", "-q", "-b", rama)
    return {"repo": repo, "tarea": tarea, "rama": rama, "ruta_base": ruta_base}


def _lineas_baseline(tarea: Path) -> list[str]:
    return [l for l in tarea.read_text(encoding="utf-8").splitlines() if l.startswith("Baseline:")]


# ───────────────────────── casos de comparación ─────────────────────────

def test_baseline_sin_cambios(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\nsrc/B.java\t520\n")
    _escribir(ctx["repo"], "src/A.java", "class A {}\n")
    sha = _commit(ctx["repo"], "sin tocar baseline")
    salida = srv.update_task(project="erp", id="T-001", status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    assert salida.startswith("T-001 → in_review")
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: unchanged"]


def test_baseline_fila_agregada_y_valor_subido(srv, entorno):
    ctx = _preparar(srv, entorno, "src/Old.java\t599\nsrc/Keep.java\t510\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/Old.java\t640\nsrc/Keep.java\t510\nsrc/New.java\t512\n")
    sha = _commit(ctx["repo"], "sube y agrega")
    salida = srv.update_task(project="erp", id="T-001", status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    assert salida.startswith("T-001 → in_review")
    assert _lineas_baseline(ctx["tarea"]) == [
        "Baseline: 1 row(s) added (src/New.java 512); 1 value(s) raised (src/Old.java 599→640)"
    ]


def test_baseline_combinado_con_bajadas_y_eliminadas(srv, entorno):
    ctx = _preparar(srv, entorno,
                    "src/Old.java\t599\nsrc/Down.java\t600\nsrc/Gone.java\t550\n")
    _escribir(ctx["repo"], RUTA_BASE,
              "src/Old.java\t640\nsrc/Down.java\t530\nsrc/New.java\t512\n")
    sha = _commit(ctx["repo"], "todos los tipos")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == [
        "Baseline: 1 row(s) added (src/New.java 512); 1 value(s) raised (src/Old.java 599→640); 2 lowered/removed"
    ]


def test_baseline_solo_bajadas_y_eliminadas(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t600\nsrc/B.java\t550\nsrc/C.java\t510\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t540\nsrc/C.java\t510\n")
    sha = _commit(ctx["repo"], "baja y quita")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: lowered only (2)"]


def test_baseline_archivo_nuevo_en_tarea(srv, entorno):
    ctx = _preparar(srv, entorno, None)
    _escribir(ctx["repo"], RUTA_BASE, "# comentario\n\nsrc/A.java\t510\nsrc/B.java\t620\nsrc/C.java\t700\n")
    sha = _commit(ctx["repo"], "crea baseline")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: new file (3 rows)"]


def test_baseline_archivo_borrado_en_tarea(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t510\n")
    (ctx["repo"] / RUTA_BASE).unlink()
    sha = _commit(ctx["repo"], "borra baseline")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: missing"]


def test_baseline_fila_mal_formada(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t510\nsrc/B.java\t520\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t510\nsrc/B.java no-tab\nlinea rota\n")
    sha = _commit(ctx["repo"], "mal formada")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: changed, unparseable (+2/-1 lines)"]


def test_baseline_fila_mal_formada_en_base(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java mal\nsrc/B.java\t520\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java mal\nsrc/B.java\t530\n")
    sha = _commit(ctx["repo"], "cambia otra linea")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: changed, unparseable (+1/-1 lines)"]


def test_baseline_ignora_comentarios_y_lineas_vacias(srv, entorno):
    ctx = _preparar(srv, entorno, "# encabezado\n\nsrc/A.java\t599\n")
    _escribir(ctx["repo"], RUTA_BASE, "  # comentario sangrado\n\n# otro\nsrc/A.java\t599\n\n")
    sha = _commit(ctx["repo"], "solo comentarios y vacias")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: unchanged"]


def test_proyecto_sin_size_baseline_no_agrega_linea(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n", configurar=False)
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t700\n")
    sha = _commit(ctx["repo"], "sube sin config")
    salida = srv.update_task(project="erp", id="T-001", status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    assert salida.startswith("T-001 → in_review")
    assert "Baseline:" not in salida and _lineas_baseline(ctx["tarea"]) == []

    # Configurar y quitar con "inherit": tampoco agrega línea en otra tarea
    assert not srv.update_project(name="erp", size_baseline=RUTA_BASE).startswith("ERROR")
    assert not srv.update_project(name="erp", size_baseline="inherit").startswith("ERROR")
    srv.create_task(project="erp", title="Segunda", goal="g", acceptance_criteria="c")
    srv.update_task(project="erp", id="T-002", status="in_progress")
    salida2 = srv.update_task(project="erp", id="T-002", status="in_review",
                              result="Hecho.\nStructure: none", commit=sha)
    tarea2 = next((entorno["base"] / ".ratifact" / "erp" / "tasks").glob("T-002*.md"))
    assert salida2.startswith("T-002 → in_review") and "Baseline:" not in salida2
    assert _lineas_baseline(tarea2) == []


# ───────────────────────── errores de git / sin repo ─────────────────────────

def test_baseline_sin_repo_git_cambia_estado_y_avisa(srv, entorno):
    carpeta = entorno["base"] / "plano"
    carpeta.mkdir(parents=True)
    _escribir(carpeta, "baseline.tsv", "a.py\t510\n")
    srv.register_project(name="plano", path=str(carpeta))
    srv.update_project(name="plano", delegation="off", size_baseline="baseline.tsv")
    srv.create_task(project="plano", title="Algo", goal="g", acceptance_criteria="c")
    srv.update_task(project="plano", id="T-001", status="in_progress")
    salida = srv.update_task(project="plano", id="T-001", status="in_review", result="Hecho.\nStructure: none")
    tarea = next((entorno["base"] / ".ratifact" / "plano" / "tasks").glob("T-001*.md"))
    assert salida.startswith("T-001 → in_review")
    assert "status: in_review" in tarea.read_text(encoding="utf-8")
    assert _lineas_baseline(tarea) == []
    assert "⚠" in salida and "not a git repository" in salida
    assert sin_citas(salida, ("T-001",)) == []


def test_baseline_git_no_disponible_cambia_estado_y_avisa(srv, entorno, monkeypatch):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n")
    import ratifact.linea_base as lb
    monkeypatch.setattr(lb, "_git", lambda *a, **k: None)
    salida = srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none")
    assert salida.startswith("T-001 → in_review")
    assert "status: in_review" in ctx["tarea"].read_text(encoding="utf-8")
    assert _lineas_baseline(ctx["tarea"]) == []
    assert "⚠" in salida and "git" in salida.lower()
    assert sin_citas(salida, ("T-001",)) == []


# ───────────────────────── refs, árbol de trabajo, multirepo y bordes ─────────────────────────

def test_baseline_usa_parametro_commit_y_sino_rama_de_tarea(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t610\n")
    sha1 = _commit(ctx["repo"], "primer commit")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t650\n")
    _commit(ctx["repo"], "segundo commit")

    # Con commit explícito lee sha1 (610), aunque la rama esté en 650
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha1)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: 1 value(s) raised (src/A.java 599→610)"]

    # Sin commit lee la rama de la tarea (650)
    srv.request_changes(project="erp", id="T-001", findings="f")
    srv.update_task(project="erp", id="T-001", status="in_progress")
    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho 2.\nStructure: none")
    assert _lineas_baseline(ctx["tarea"])[-1] == "Baseline: 1 value(s) raised (src/A.java 599→650)"


def test_baseline_no_modifica_arbol_ni_indice_de_git(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n")
    _escribir(ctx["repo"], RUTA_BASE, "src/A.java\t640\n")
    sha = _commit(ctx["repo"], "sube en rama de tarea")
    # Volvemos a prod y ensuciamos árbol, índice y archivos sin seguimiento
    _git(ctx["repo"], "checkout", "-q", "prod")
    _escribir(ctx["repo"], "staged.txt", "en indice\n")
    _git(ctx["repo"], "add", "staged.txt")
    _escribir(ctx["repo"], "README.md", "# modificado sin commit\n")
    _escribir(ctx["repo"], "untracked.txt", "sin seguimiento\n")
    estado_antes = _git(ctx["repo"], "status", "--porcelain")
    rama_antes = _git(ctx["repo"], "branch", "--show-current")

    srv.update_task(project="erp", id="T-001", status="in_review", result="Hecho.\nStructure: none", commit=sha)
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: 1 value(s) raised (src/A.java 599→640)"]
    assert _git(ctx["repo"], "status", "--porcelain") == estado_antes
    assert _git(ctx["repo"], "branch", "--show-current") == rama_antes


def test_baseline_multirepo_usa_config_del_repo_de_la_tarea(srv, entorno):
    raiz = entorno["base"] / "suite"
    back = _crear_repo_prod(raiz / "backend", "src/A.java\t599\n", "baseline.tsv")
    front = crear_repo(raiz / "frontend")
    srv.register_project(name="suite", path=str(raiz))
    srv.update_project(name="suite", delegation="off")
    assert not srv.update_project(name="suite", repo="backend", main_branch="prod",
                                  size_baseline="baseline.tsv").startswith("ERROR")

    srv.create_task(project="suite", title="En back", goal="g", acceptance_criteria="c", repo="backend")
    srv.update_task(project="suite", id="T-001", status="in_progress")
    t1 = next((entorno["base"] / ".ratifact" / "suite" / "tasks").glob("T-001*.md"))
    rama1 = next(l.split(": ", 1)[1] for l in t1.read_text().splitlines() if l.startswith("branch: "))
    _git(back, "checkout", "-q", "-b", rama1)
    _escribir(back, "baseline.tsv", "src/A.java\t620\n")
    _commit(back, "sube back")
    srv.update_task(project="suite", id="T-001", status="in_review", result="Hecho.\nStructure: none")
    assert _lineas_baseline(t1) == ["Baseline: 1 value(s) raised (src/A.java 599→620)"]

    srv.create_task(project="suite", title="En front", goal="g", acceptance_criteria="c", repo="frontend")
    srv.update_task(project="suite", id="T-002", status="in_progress")
    t2 = next((entorno["base"] / ".ratifact" / "suite" / "tasks").glob("T-002*.md"))
    rama2 = next(l.split(": ", 1)[1] for l in t2.read_text().splitlines() if l.startswith("branch: "))
    _git(front, "checkout", "-q", "-b", rama2)
    srv.update_task(project="suite", id="T-002", status="in_review", result="Hecho.\nStructure: none")
    assert _lineas_baseline(t2) == []


def test_baseline_con_resultado_vacio_guarda_linea(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n")
    srv.update_task(project="erp", id="T-001", status="in_review")
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: unchanged"]


def test_baseline_correccion_solo_workers_no_duplica_bloque(srv, entorno):
    ctx = _preparar(srv, entorno, "src/A.java\t599\n")
    srv.update_project(name="erp", delegation="required")
    srv.update_task(project="erp", id="T-001", status="in_review",
                    result="Hecho.\nStructure: none\nWorkers: none — reason: x")
    salida = srv.update_task(project="erp", id="T-001", status="in_review",
                             result="Workers: none — reason: y")
    assert "Workers line replaced" in salida
    assert _lineas_baseline(ctx["tarea"]) == ["Baseline: unchanged"]


def test_baseline_docstrings_y_docs_describen_campos_y_linea(srv):
    doc_up = srv.update_project.__doc__ or ""
    doc_ut = srv.update_task.__doc__ or ""
    assert "main_branch" in doc_up and "size_baseline" in doc_up
    assert "Baseline:" in doc_ut and "size_baseline" in doc_ut
    readme = (RAIZ_REPO / "README.md").read_text(encoding="utf-8")
    leeme = (RAIZ_REPO / "LEEME.md").read_text(encoding="utf-8")
    for texto in (readme, leeme):
        assert "main_branch" in texto and "size_baseline" in texto and "Baseline:" in texto
