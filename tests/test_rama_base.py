"""Línea `Branch base:` en `update_task(..., 'in_review')` (ADR-071): comprobación de solo lectura con git
y actualización rápida de la rama principal en `/run-task`."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from conftest import RAIZ_REPO
from test_textos_sin_adr import sin_citas


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return r.stdout.strip()


def _commit(repo: Path, archivo: str, contenido: str, msg: str = "c") -> str:
    destino = repo / archivo
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _crear_repo_rama(ruta: Path, rama: str = "main", con_remoto: bool = False) -> tuple[Path, Path | None]:
    ruta.mkdir(parents=True, exist_ok=True)
    _git(ruta, "init", "-q", "-b", rama)
    _commit(ruta, "README.md", "# demo\n", f"base en {rama}")
    remoto: Path | None = None
    if con_remoto:
        remoto = ruta.parent / f"{ruta.name}-origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", rama, str(remoto)], check=True)
        _git(ruta, "remote", "add", "origin", str(remoto))
        _git(ruta, "push", "-q", "-u", "origin", rama)
    return ruta, remoto


def _push_en_remoto(remoto: Path, tmp: Path, rama: str, cantidad: int, prefijo: str = "remoto") -> None:
    clon = tmp / f"clon-{prefijo}"
    subprocess.run(["git", "clone", "-q", "-b", rama, str(remoto), str(clon)], check=True)
    for i in range(1, cantidad + 1):
        _commit(clon, f"{prefijo}_{i}.txt", f"{prefijo} {i}\n", f"{prefijo} {i}")
    _git(clon, "push", "-q", "origin", rama)


def _registrar(srv, entorno, nombre: str, repo: Path, *, main_branch: str = "") -> None:
    salida = srv.register_project(name=nombre, path=str(repo))
    assert not salida.startswith("ERROR"), salida
    kwargs = {"delegation": "off"}
    if main_branch:
        kwargs["main_branch"] = main_branch
    up = srv.update_project(name=nombre, **kwargs)
    assert not up.startswith("ERROR"), up


def _crear_tarea(srv, entorno, proyecto: str, titulo: str = "Cambio", repo: str = "") -> tuple[str, Path, str]:
    kwargs = {"repo": repo} if repo else {}
    creada = srv.create_task(project=proyecto, title=titulo, goal="g", acceptance_criteria="c", **kwargs)
    id_ = creada.split()[0]
    srv.update_task(project=proyecto, id=id_, status="in_progress")
    tarea = next((entorno["base"] / ".ratifact" / proyecto / "tasks").glob(f"{id_}*.md"))
    rama = next(l.split(": ", 1)[1] for l in tarea.read_text(encoding="utf-8").splitlines() if l.startswith("branch: "))
    return id_, tarea, rama


def _lineas_rama_base(tarea: Path) -> list[str]:
    return [l for l in tarea.read_text(encoding="utf-8").splitlines() if l.startswith("Branch base:")]


# ───────────────────────── casos al día y sin remoto ─────────────────────────

def test_rama_base_al_dia_con_local_y_remoto(srv, entorno):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=True)
    _registrar(srv, entorno, "demo", repo)
    id_, tarea, rama = _crear_tarea(srv, entorno, "demo")
    _git(repo, "checkout", "-q", "-b", rama)
    sha = _commit(repo, "cambio.txt", "ok\n", "trabajo")

    salida = srv.update_task(project="demo", id=id_, status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    assert re.fullmatch(rf"{id_} → in_review · commit \S+", salida), salida
    assert _lineas_rama_base(tarea) == ["Branch base: up to date with main and origin/main"]


def test_rama_base_sin_remoto_al_dia_y_atrasada(srv, entorno):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=False)
    _registrar(srv, entorno, "demo", repo)
    id1, tarea1, rama1 = _crear_tarea(srv, entorno, "demo", "Primera")
    _git(repo, "checkout", "-q", "-b", rama1)
    sha1 = _commit(repo, "a.txt", "1\n", "trabajo 1")

    salida1 = srv.update_task(project="demo", id=id1, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha1)
    assert re.fullmatch(rf"{id1} → in_review · commit \S+", salida1), salida1
    assert _lineas_rama_base(tarea1) == ["Branch base: up to date with main"]

    # main avanza 2 commits después de creada la rama de T-002
    _git(repo, "checkout", "-q", "main")
    id2, tarea2, rama2 = _crear_tarea(srv, entorno, "demo", "Segunda")
    _git(repo, "checkout", "-q", "-b", rama2)
    sha2 = _commit(repo, "b.txt", "2\n", "trabajo 2")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "m1.txt", "m1\n", "avance 1")
    _commit(repo, "m2.txt", "m2\n", "avance 2")

    salida2 = srv.update_task(project="demo", id=id2, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha2)
    esperada = "Branch base: missing 2 commit(s) of main"
    assert _lineas_rama_base(tarea2) == [esperada]
    assert f"⚠ {esperada}" in salida2
    assert sin_citas(salida2, (id2,)) == []


# ───────────────────────── avances de local y origin ─────────────────────────

def test_rama_base_creada_antes_de_que_principal_avanzara(srv, entorno):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=True)
    _registrar(srv, entorno, "demo", repo)
    id_, tarea, rama = _crear_tarea(srv, entorno, "demo")
    _git(repo, "checkout", "-q", "-b", rama)
    sha = _commit(repo, "t.txt", "t\n", "commit tarea")

    _git(repo, "checkout", "-q", "main")
    _commit(repo, "m1.txt", "1\n", "m1")
    _commit(repo, "m2.txt", "2\n", "m2")
    _git(repo, "push", "-q", "origin", "main")

    salida = srv.update_task(project="demo", id=id_, status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    esperada = "Branch base: missing 2 commit(s) of main; missing 2 commit(s) of origin/main"
    assert _lineas_rama_base(tarea) == [esperada]
    assert f"⚠ {esperada}" in salida
    assert "behind" not in salida
    assert sin_citas(salida, (id_,)) == []

    # Si main local tiene 1 commit adicional sin push, local NO está atrasada respecto de origin
    _commit(repo, "m3.txt", "3\n", "m3 local")
    srv.request_changes(project="demo", id=id_, findings="revisar")
    srv.update_task(project="demo", id=id_, status="in_progress")
    salida2 = srv.update_task(project="demo", id=id_, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha)
    esperada2 = "Branch base: missing 3 commit(s) of main; missing 2 commit(s) of origin/main"
    assert _lineas_rama_base(tarea)[-1] == esperada2
    assert f"⚠ {esperada2}" in salida2
    assert "behind" not in salida2


def test_rama_base_principal_local_atrasada_respecto_de_origin(srv, entorno):
    repo, remoto = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=True)
    assert remoto is not None
    _registrar(srv, entorno, "demo", repo)
    _push_en_remoto(remoto, entorno["tmp"], "main", 2, prefijo="ori")
    _git(repo, "fetch", "-q", "origin")

    # Caso A: tarea creada desde la principal local atrasada
    id1, tarea1, rama1 = _crear_tarea(srv, entorno, "demo", "Desde local atrasada")
    _git(repo, "checkout", "-q", "-b", rama1, "main")
    sha1 = _commit(repo, "t1.txt", "t1\n", "tarea 1")
    salida1 = srv.update_task(project="demo", id=id1, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha1)
    esperada1 = "Branch base: missing 2 commit(s) of origin/main; local main is 2 commit(s) behind origin/main"
    assert _lineas_rama_base(tarea1) == [esperada1]
    assert f"⚠ {esperada1}" in salida1
    assert sin_citas(salida1, (id1,)) == []

    # Caso B: tarea al día con local y origin, pero la principal local sigue atrasada
    id2, tarea2, rama2 = _crear_tarea(srv, entorno, "demo", "Desde origin")
    _git(repo, "checkout", "-q", "-b", rama2, "origin/main")
    sha2 = _commit(repo, "t2.txt", "t2\n", "tarea 2")
    salida2 = srv.update_task(project="demo", id=id2, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha2)
    esperada2 = "Branch base: up to date with main and origin/main; local main is 2 commit(s) behind origin/main"
    assert _lineas_rama_base(tarea2) == [esperada2]
    assert f"⚠ {esperada2}" in salida2
    assert sin_citas(salida2, (id2,)) == []

    # Caso C: principal local divergente respecto de origin (1 commit local y 2 remotos)
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "div.txt", "div\n", "commit divergente local")
    id3, tarea3, rama3 = _crear_tarea(srv, entorno, "demo", "Antes divergencia")
    _git(repo, "checkout", "-q", "-b", rama3, "main~1")
    sha3 = _commit(repo, "t3.txt", "t3\n", "tarea 3")
    salida3 = srv.update_task(project="demo", id=id3, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha3)
    esperada3 = ("Branch base: missing 1 commit(s) of main; missing 2 commit(s) of origin/main; "
                 "local main is 2 commit(s) behind origin/main")
    assert _lineas_rama_base(tarea3) == [esperada3]
    assert f"⚠ {esperada3}" in salida3


# ───────────────────────── main_branch, master, commit vs rama y multirepo ─────────────────────────

def test_rama_base_main_branch_prod_y_master(srv, entorno):
    repo_prod, _ = _crear_repo_rama(entorno["base"] / "erp" / "codigo", rama="prod", con_remoto=True)
    _registrar(srv, entorno, "erp", repo_prod, main_branch="prod")
    id1, tarea1, rama1 = _crear_tarea(srv, entorno, "erp", "En prod")
    _git(repo_prod, "checkout", "-q", "-b", rama1)
    sha1 = _commit(repo_prod, "p.txt", "ok\n", "cambio prod")
    salida1 = srv.update_task(project="erp", id=id1, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha1)
    assert re.fullmatch(rf"{id1} → in_review · commit \S+", salida1), salida1
    assert _lineas_rama_base(tarea1) == ["Branch base: up to date with prod and origin/prod"]

    _git(repo_prod, "checkout", "-q", "prod")
    _commit(repo_prod, "prod_new.txt", "n\n", "avance prod")
    _git(repo_prod, "push", "-q", "origin", "prod")
    srv.request_changes(project="erp", id=id1, findings="otra vuelta")
    srv.update_task(project="erp", id=id1, status="in_progress")
    salida1b = srv.update_task(project="erp", id=id1, status="in_review",
                               result="Hecho.\nStructure: none", commit=sha1)
    esperada_prod = "Branch base: missing 1 commit(s) of prod; missing 1 commit(s) of origin/prod"
    assert _lineas_rama_base(tarea1)[-1] == esperada_prod
    assert f"⚠ {esperada_prod}" in salida1b

    # Sin main_branch configurado, usa master si no hay main
    repo_m, _ = _crear_repo_rama(entorno["base"] / "legacy" / "codigo", rama="master", con_remoto=False)
    _registrar(srv, entorno, "legacy", repo_m)
    id2, tarea2, rama2 = _crear_tarea(srv, entorno, "legacy", "En master")
    _git(repo_m, "checkout", "-q", "-b", rama2)
    _commit(repo_m, "m.txt", "ok\n", "cambio master")
    salida2 = srv.update_task(project="legacy", id=id2, status="in_review", result="Hecho.\nStructure: none")
    assert re.fullmatch(rf"{id2} → in_review · commit \S+", salida2), salida2
    assert _lineas_rama_base(tarea2) == ["Branch base: up to date with master"]


def test_rama_base_usa_commit_y_sino_punta_de_rama(srv, entorno):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=False)
    _registrar(srv, entorno, "demo", repo)
    id_, tarea, rama = _crear_tarea(srv, entorno, "demo")
    _git(repo, "checkout", "-q", "-b", rama)
    sha_viejo = _commit(repo, "t.txt", "v1\n", "commit antes de avance")

    _git(repo, "checkout", "-q", "main")
    _commit(repo, "m.txt", "m\n", "avance main")
    _git(repo, "checkout", "-q", rama)
    _git(repo, "merge", "-q", "-m", "trae main", "main")

    # Con commit explícito evalúa sha_viejo (le falta 1 commit de main)
    salida1 = srv.update_task(project="demo", id=id_, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha_viejo)
    assert _lineas_rama_base(tarea) == ["Branch base: missing 1 commit(s) of main"]
    assert "⚠ Branch base: missing 1 commit(s) of main" in salida1

    # Sin commit evalúa la punta de la rama de la tarea (ya incluye main)
    srv.request_changes(project="demo", id=id_, findings="ok")
    srv.update_task(project="demo", id=id_, status="in_progress")
    salida2 = srv.update_task(project="demo", id=id_, status="in_review", result="Hecho.\nStructure: none")
    assert re.fullmatch(rf"{id_} → in_review · commit \S+", salida2), salida2
    assert _lineas_rama_base(tarea)[-1] == "Branch base: up to date with main"


def test_rama_base_multirepo_con_repo(srv, entorno):
    raiz = entorno["base"] / "suite"
    back, _ = _crear_repo_rama(raiz / "backend", rama="prod", con_remoto=True)
    front, _ = _crear_repo_rama(raiz / "frontend", rama="main", con_remoto=False)
    assert not srv.register_project(name="suite", path=str(raiz)).startswith("ERROR")
    assert not srv.update_project(name="suite", delegation="off").startswith("ERROR")
    assert not srv.update_project(name="suite", repo="backend", main_branch="prod").startswith("ERROR")

    id1, t1, r1 = _crear_tarea(srv, entorno, "suite", "En back", repo="backend")
    _git(back, "checkout", "-q", "-b", r1)
    sha1 = _commit(back, "b.txt", "1\n", "back")
    _git(back, "checkout", "-q", "prod")
    _commit(back, "p.txt", "2\n", "avance prod")
    _git(back, "push", "-q", "origin", "prod")
    salida1 = srv.update_task(project="suite", id=id1, status="in_review",
                              result="Hecho.\nStructure: none", commit=sha1)
    esp1 = "Branch base: missing 1 commit(s) of prod; missing 1 commit(s) of origin/prod"
    assert _lineas_rama_base(t1) == [esp1]
    assert f"⚠ {esp1}" in salida1

    id2, t2, r2 = _crear_tarea(srv, entorno, "suite", "En front", repo="frontend")
    _git(front, "checkout", "-q", "-b", r2)
    _commit(front, "f.txt", "1\n", "front")
    salida2 = srv.update_task(project="suite", id=id2, status="in_review", result="Hecho.\nStructure: none")
    assert re.fullmatch(rf"{id2} → in_review · commit \S+", salida2), salida2
    assert _lineas_rama_base(t2) == ["Branch base: up to date with main"]


# ───────────────────────── solo lectura y errores que no bloquean ─────────────────────────

def test_rama_base_solo_lectura_sin_fetch_ni_cambios(srv, entorno):
    repo, remoto = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=True)
    assert remoto is not None
    _registrar(srv, entorno, "demo", repo)
    id_, tarea, rama = _crear_tarea(srv, entorno, "demo")
    _git(repo, "checkout", "-q", "-b", rama)
    sha = _commit(repo, "t.txt", "t\n", "trabajo")

    # El remoto avanza sin que el repo local haga fetch: ratifact NO debe hacer fetch
    _push_en_remoto(remoto, entorno["tmp"], "main", 2, prefijo="nofetch")

    # Ensuciar árbol, índice y archivos sin seguimiento en main
    _git(repo, "checkout", "-q", "main")
    (repo / "staged.txt").write_text("indice\n", encoding="utf-8")
    _git(repo, "add", "staged.txt")
    (repo / "README.md").write_text("# modificado\n", encoding="utf-8")
    (repo / "untracked.txt").write_text("nuevo\n", encoding="utf-8")

    refs_antes = _git(repo, "for-each-ref")
    estado_antes = _git(repo, "status", "--porcelain")
    conteo_antes = _git(repo, "rev-list", "--all", "--count")
    rama_antes = _git(repo, "branch", "--show-current")

    salida = srv.update_task(project="demo", id=id_, status="in_review",
                             result="Hecho.\nStructure: none", commit=sha)
    assert re.fullmatch(rf"{id_} → in_review · commit \S+", salida), salida
    assert _lineas_rama_base(tarea) == ["Branch base: up to date with main and origin/main"]
    assert _git(repo, "for-each-ref") == refs_antes
    assert _git(repo, "status", "--porcelain") == estado_antes
    assert _git(repo, "rev-list", "--all", "--count") == conteo_antes
    assert _git(repo, "branch", "--show-current") == rama_antes


def test_rama_base_sin_repo_git_cambia_estado_y_avisa(srv, entorno):
    carpeta = entorno["base"] / "plano"
    carpeta.mkdir(parents=True)
    (carpeta / "archivo.txt").write_text("hola\n", encoding="utf-8")
    _registrar(srv, entorno, "plano", carpeta)
    id_, tarea, _ = _crear_tarea(srv, entorno, "plano", "Algo")

    salida = srv.update_task(project="plano", id=id_, status="in_review", result="Hecho.\nStructure: none")
    assert salida.startswith(f"{id_} → in_review")
    assert "status: in_review" in tarea.read_text(encoding="utf-8")
    assert _lineas_rama_base(tarea) == []
    avisos = [l for l in salida.splitlines() if l.startswith("⚠")]
    assert len(avisos) == 1 and "not a git repository" in avisos[0]
    assert sin_citas(salida, (id_,)) == []


def test_rama_base_git_falla_o_principal_no_existe_no_bloquea(srv, entorno, monkeypatch):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=False)
    _registrar(srv, entorno, "demo", repo, main_branch="release")
    id1, tarea1, rama1 = _crear_tarea(srv, entorno, "demo", "Sin release")
    _git(repo, "checkout", "-q", "-b", rama1)
    _commit(repo, "a.txt", "1\n", "c")

    salida1 = srv.update_task(project="demo", id=id1, status="in_review", result="Hecho.\nStructure: none")
    assert salida1.startswith(f"{id1} → in_review")
    assert "status: in_review" in tarea1.read_text(encoding="utf-8")
    assert _lineas_rama_base(tarea1) == []
    assert "⚠" in salida1 and "'release'" in salida1
    assert sin_citas(salida1, (id1,)) == []

    # Git no disponible
    assert not srv.update_project(name="demo", main_branch="main").startswith("ERROR")
    id2, tarea2, rama2 = _crear_tarea(srv, entorno, "demo", "Sin git")
    _git(repo, "checkout", "-q", "-b", rama2)
    _commit(repo, "b.txt", "2\n", "c2")
    import ratifact.linea_base as lb
    monkeypatch.setattr(lb, "_git", lambda *a, **k: None)
    salida2 = srv.update_task(project="demo", id=id2, status="in_review", result="Hecho.\nStructure: none")
    assert salida2.startswith(f"{id2} → in_review")
    assert "status: in_review" in tarea2.read_text(encoding="utf-8")
    assert _lineas_rama_base(tarea2) == []
    assert "⚠" in salida2 and "git" in salida2.lower()
    assert sin_citas(salida2, (id2,)) == []


def test_rama_base_correccion_solo_workers_no_duplica(srv, entorno):
    repo, _ = _crear_repo_rama(entorno["base"] / "demo" / "codigo", rama="main", con_remoto=False)
    assert not srv.register_project(name="demo", path=str(repo)).startswith("ERROR")
    assert not srv.update_project(name="demo", delegation="required").startswith("ERROR")
    id_, tarea, rama = _crear_tarea(srv, entorno, "demo", "Con workers")
    _git(repo, "checkout", "-q", "-b", rama)
    _commit(repo, "w.txt", "1\n", "c")
    srv.update_task(project="demo", id=id_, status="in_review",
                    result="Hecho.\nStructure: none\nWorkers: none — reason: x")
    salida = srv.update_task(project="demo", id=id_, status="in_review",
                             result="Workers: none — reason: y")
    assert "Workers line replaced" in salida
    assert _lineas_rama_base(tarea) == ["Branch base: up to date with main"]


# ───────────────────────── skill y documentación pública ─────────────────────────

def test_skill_actualiza_principal_antes_de_crear_rama_sin_ids():
    skill = (RAIZ_REPO / "ratifact" / "skills" / "run-task" / "SKILL.md").read_text(encoding="utf-8")
    preparar = skill.split("## 1. Prepare")[1].split("## 2. Execute")[0]
    assert "fetch" in preparar.lower()
    assert "--ff-only" in preparar or "fast-forward" in preparar.lower()
    assert "stop" in preparar.lower()
    assert sin_citas(skill, ("T-001",)) == []


def test_docs_describen_branch_base_junto_a_baseline_sin_ids():
    for nombre in ("README.md", "LEEME.md"):
        texto = (RAIZ_REPO / nombre).read_text(encoding="utf-8")
        assert "Branch base:" in texto, nombre
        idx_base = texto.index("Baseline:")
        idx_rama = texto.index("Branch base:")
        assert abs(idx_rama - idx_base) < 1200, nombre
        assert sin_citas(texto, ("T-001", "T-002", "P-001", "p-1")) == [], nombre
