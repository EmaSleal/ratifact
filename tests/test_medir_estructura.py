"""scripts/medir_estructura.py (T-033): synthetic transcripts and a temporary git repo."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "medir_estructura.py"
SENTINELA = "SENTINELA-SECRETA-12345"


@pytest.fixture(scope="module")
def m():
    spec = importlib.util.spec_from_file_location("medir_estructura", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["medir_estructura"] = mod
    spec.loader.exec_module(mod)
    return mod


def numerado(n: int, extra: str = "") -> str:
    return "\n".join(f"{i}\tlinea {i}{extra}" for i in range(1, n + 1))


def uso(ident, ruta, cwd, rama="main", ts="2026-01-01T00:00:01Z", side=False, **inp):
    return {"type": "assistant", "cwd": cwd, "gitBranch": rama, "timestamp": ts, "isSidechain": side,
            "message": {"content": [{"type": "tool_use", "id": ident, "name": "Read",
                                     "input": {"file_path": ruta, **inp}}]}}


def res(ident, contenido, cwd, rama="main", ts="2026-01-01T00:00:02Z", side=False, **extra):
    return {"type": "user", "cwd": cwd, "gitBranch": rama, "timestamp": ts, "isSidechain": side,
            "message": {"content": [{"type": "tool_result", "tool_use_id": ident, "content": contenido, **extra}]}}


def escribir(ruta: Path, lineas: list):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("".join(json.dumps(x) + "\n" for x in lineas))


@pytest.fixture
def mundo(tmp_path):
    proy = tmp_path / "proj"
    proy.mkdir()
    (proy / "grande.py").write_text("x = 1\n" * 600)
    base = tmp_path / "claude" / "projects"
    return {"proy": proy, "cwd": str(proy), "base": base, "sesion": base / "p" / "s1.jsonl"}


def medir(m, w, proyectos=None, dias=1):
    omit = Counter()
    g = m.agrupar(m.cargar_sesiones(w["base"], dias, omit), proyectos or [])
    return g, omit


def todas(g):
    return [x for gr in g.values() for x in gr.lecturas]


def test_pareo_y_dedup(m, mundo):
    c = mundo["cwd"]
    l1, r1 = uso("a", f"{c}/a.py", c), res("a", numerado(10), c)
    escribir(mundo["sesion"], [l1, l1, r1, r1, res("a", numerado(99), c)])
    g, omit = medir(m, mundo)
    lect = todas(g)
    assert len(lect) == 1 and lect[0].chars == len(numerado(10)) and lect[0].cubo == "<300"
    assert list(g.values())[0].total_chars == len(numerado(10))
    # content as a list of text blocks
    escribir(mundo["sesion"], [uso("b", f"{c}/b.py", c),
                               res("b", [{"type": "text", "text": "abc\n"}, {"type": "text", "text": "de"}], c)])
    assert todas(medir(m, mundo)[0])[0].chars == 6


def test_cubos_y_sin_dato(m, mundo):
    c = mundo["cwd"]
    casos = [(299, "<300"), (300, "300-500"), (499, "300-500"), (500, "500-1000"), (999, "500-1000"),
             (1000, "1000-2000"), (2000, "1000-2000"), (2001, ">2000")]
    lineas = []
    for i, (n, _) in enumerate(casos):
        lineas += [uso(f"u{i}", f"{c}/f{i}.py", c), res(f"u{i}", numerado(n), c)]
    # range read of a 600-line file on disk, and range read of a file that no longer exists
    lineas += [uso("r1", f"{c}/grande.py", c, offset=1, limit=5), res("r1", numerado(5), c),
               uso("r2", f"{c}/borrado.py", c, offset=1, limit=5), res("r2", numerado(5), c)]
    escribir(mundo["sesion"], lineas)
    lect = todas(medir(m, mundo)[0])
    assert [x.cubo for x in lect[:8]] == [b for _, b in casos]
    assert lect[8].cubo == "500-1000" and not lect[8].completa
    assert lect[9].cubo == "sin dato"
    informe = m.informe_lecturas(medir(m, mundo)[0], Counter(), False, [])
    assert "sin dato (fuera de %): calls=1" in informe and "criterio de tamaño" in informe


def test_completa_vs_rango(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c), res("a", numerado(5), c),
                               uso("b", f"{c}/b.py", c, offset=3), res("b", numerado(3), c),
                               uso("c", f"{c}/c.py", c, limit=3), res("c", numerado(3), c)])
    lect = {x.ruta.rsplit("/", 1)[1]: x for x in todas(medir(m, mundo)[0])}
    assert lect["a.py"].completa and not lect["b.py"].completa and not lect["c.py"].completa


def test_repetidas_en_sesion_incluyendo_trabajador(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c, ts="2026-01-01T00:00:01Z"), res("a", numerado(5), c),
                               uso("b", f"{c}/a.py", c, ts="2026-01-01T00:00:03Z"), res("b", numerado(5), c),
                               uso("z", f"{c}/z.py", c, ts="2026-01-01T00:00:05Z"), res("z", numerado(5), c)])
    # another session reads the same file: not repeated there
    escribir(mundo["base"] / "p" / "s2.jsonl", [uso("q", f"{c}/a.py", c), res("q", numerado(5), c)])
    # worker file of s1 reads a.py again later: repeated within the same session
    escribir(mundo["base"] / "p" / "s1" / "subagents" / "agent-1.jsonl",
             [uso("w", f"{c}/a.py", c, ts="2026-01-01T00:00:09Z"), res("w", numerado(5), c)])
    lect = todas(medir(m, mundo)[0])
    assert sum(x.repetida for x in lect) == 2 and len(lect) == 5


def test_principal_vs_trabajador(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c), res("a", numerado(5), c),
                               uso("s", f"{c}/s.py", c, side=True), res("s", numerado(5), c, side=True)])
    escribir(mundo["base"] / "p" / "s1" / "subagents" / "agent-9.jsonl",
             [uso("w", f"{c}/w.py", c), res("w", numerado(5), c)])
    lect = {x.ruta.rsplit("/", 1)[1]: x for x in todas(medir(m, mundo)[0])}
    assert not lect["a.py"].trabajador and lect["s.py"].trabajador and lect["w.py"].trabajador


def test_filtro_de_extensiones_y_porcentaje(m, mundo):
    c = mundo["cwd"]
    lineas = []
    for i, nombre in enumerate(["a.md", "b.json", "c.lock", "d.txt", "e.py"]):
        lineas += [uso(f"u{i}", f"{c}/{nombre}", c), res(f"u{i}", "x" * 100, c)]
    escribir(mundo["sesion"], lineas)
    g, _ = medir(m, mundo)
    assert [x.ruta.rsplit("/", 1)[1] for x in todas(g)] == ["e.py"]
    assert list(g.values())[0].total_chars == 500
    assert "= 20.0%" in m.informe_lecturas(g, Counter(), False, [])


def test_agrupacion_por_proyecto_y_rama(m, mundo, tmp_path):
    c = mundo["cwd"]
    otro = str(tmp_path / "otro")
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c, rama="r1"), res("a", numerado(5), c, rama="r1"),
                               uso("b", f"{c}/b.py", c, rama="r2"), res("b", numerado(5), c, rama="r2")])
    escribir(mundo["base"] / "p" / "s2.jsonl", [uso("c", f"{otro}/c.py", otro), res("c", numerado(5), otro)])
    g, _ = medir(m, mundo, proyectos=[c])
    assert sorted(k[1] for k in g) == ["r1", "r2"] and all(k[0] == c for k in g)
    assert len(medir(m, mundo)[0]) == 3


def test_tolerancia_a_basura(m, mundo):
    c = mundo["cwd"]
    mundo["sesion"].parent.mkdir(parents=True)
    mundo["sesion"].write_text("no es json\n[1,2]\n" + json.dumps(uso("a", f"{c}/a.py", c)) + "\n"
                               + json.dumps(res("a", numerado(5), c)) + "\n"
                               + json.dumps({"message": {"content": [7, {"type": "tool_use", "name": "Read"}]}}) + "\n")
    g, omit = medir(m, mundo)
    assert len(todas(g)) == 1 and omit["lineas"] >= 3


def test_privacidad_no_imprime_contenido_ni_rutas(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso("a", f"{c}/ruta_secreta.py", c, offset=1, limit=3),
                               res("a", numerado(5, SENTINELA), c)])
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(mundo["base"].parent)}
    p = subprocess.run([sys.executable, str(SCRIPT), "lecturas", "--dias", "1"], capture_output=True, text=True,
                       env=env)
    assert p.returncode == 0 and SENTINELA not in p.stdout + p.stderr
    assert "ruta_secreta" not in p.stdout
    p = subprocess.run([sys.executable, str(SCRIPT), "lecturas", "--dias", "1", "--base", str(mundo["base"]),
                        "--proyecto", c, "--rutas"], capture_output=True, text=True)
    assert SENTINELA not in p.stdout + p.stderr and "ruta_secreta.py" in p.stdout
    assert f"{c}/" not in p.stdout          # relative to the project


def git(repo, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def test_repos_lineas_anadidas_a_archivos_grandes(m, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for k, v in (("user.name", "t"), ("user.email", "t@local"), ("maintenance.auto", "false"), ("gc.auto", "0"),
                 ("commit.gpgsign", "false")):
        git(repo, "config", k, v)
    (repo / "grande.py").write_text("x\n" * 600)
    (repo / "pequeno.py").write_text("x\n" * 10)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "uno")
    with open(repo / "grande.py", "a") as f:
        f.write("y\n" * 50)
    with open(repo / "pequeno.py", "a") as f:
        f.write("y\n" * 5)
    (repo / "nuevo.py").write_text("z\n" * 20)
    (repo / "NOTAS.md").write_text("m\n" * 100)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "dos")
    r = m.medir_repo(str(repo), 30)
    assert r["archivos"] == 3 and r["max"] == 650 and r["mas500"] == 1 and r["mas1000"] == 0
    assert r["commits"] == 2 and r["anadidas"] == 610 + 75
    assert r["a500"] == 50 and r["a1000"] == 0
    p = subprocess.run([sys.executable, str(SCRIPT), "repos", str(repo), "--rutas"], capture_output=True, text=True)
    assert p.returncode == 0 and "a archivos con >500 antes: 50" in p.stdout and "650 grande.py" in p.stdout
    sin = subprocess.run([sys.executable, str(SCRIPT), "repos", str(repo)], capture_output=True, text=True)
    assert "grande.py" not in sin.stdout


def test_sin_dato_no_afecta_porcentajes(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c), res("a", "x" * 100, c),
                               uso("b", f"{c}/borrado.py", c, offset=1, limit=2), res("b", "y" * 900, c)])
    informe = m.informe_lecturas(medir(m, mundo)[0], Counter(), False, [])
    assert "100 / 1000 = 10.0%" in informe
    assert "completas: calls=1 chars=100 media=100 mediana=100 (100.0% de chars)" in informe.replace("  ", " ")
    assert "por rango: calls=0" in informe.replace("  ", " ")


def uso_t(ident, nombre, cwd, ts="2026-01-01T00:00:01Z", **inp):
    return {"type": "assistant", "cwd": cwd, "gitBranch": "main", "timestamp": ts,
            "message": {"content": [{"type": "tool_use", "id": ident, "name": nombre, "input": inp}]}}


@pytest.mark.parametrize("cmd,esperado", [
    ("git status", "git"), ("cd /x/y && mvn test", "mvn"), ("cd /x ; ./mvnw -q verify", "./mvnw"),
    ("FOO=1 BAR=2 gradle build", "gradle"), ("uv run --with pytest --with mcp pytest -q", "pytest"),
    ("npx tsc", "tsc"), ("sudo docker ps", "docker"), ("timeout 30 npm test", "npm"),
    ("/opt/x/bin/tool --a", "tool"),
    ("cd /a/b\nnpm test", "npm"), ("cd x || foo bar", "foo"), ("(cd x && mvn -q test)", "mvn"),
    ("{ cd x; make; }", "make"),
    ("R=/a/b; cd $R && mvn test", "mvn"), ('R=/a/b\ncd "$R"\ngit status', "git"),
    ("export X=1 && npm test", "npm"), ("cd /a", "cd"), ("git commit -m 'a; b && c'", "git"),
    ("cat x.py | head", "cat"), ("cd x\n\ncd y\ngit status", "git"), ("cat a.py | head", "cat"), ("", "?"),
])
def test_token_bash(m, cmd, esperado):
    assert m.token_bash(cmd) == esperado


def test_desglose_por_herramienta_suma_total(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [
        uso("r", f"{c}/a.py", c), res("r", numerado(5), c),
        uso_t("b1", "Bash", c, command="git log"), res("b1", "x" * 50, c),
        uso_t("b2", "Bash", c, command="cd /q && mvn test"), res("b2", "x" * 500, c),
        uso_t("g", "Grep", c, pattern="p"), res("g", "x" * 30, c),
        uso_t("e", "Edit", c, file_path="a"), res("e", "x" * 7, c),
        uso_t("t", "Task", c, prompt="p"), res("t", "x" * 40, c),
        uso_t("m", "mcp__codegraph__codegraph_explore", c), res("m", "x" * 300, c),
        res("huerfano", "x" * 11, c)])
    g, _ = medir(m, mundo)
    gr = list(g.values())[0]
    assert sum(sum(v) for v in gr.por_tool.values()) == gr.total_chars
    assert {k: sum(v) for k, v in gr.por_tool.items()} == {
        "Read": len(numerado(5)), "Bash": 550, "Grep": 30, "Edit/Write": 7, "Task/Agent": 40,
        "mcp:codegraph": 300, "otros": 11}
    assert {k: sum(v) for k, v in gr.por_bash.items()} == {"git": 50, "mvn": 500}
    informe = m.informe_lecturas(g, Counter(), False, [])
    assert informe.index("mcp:codegraph") < informe.index("Grep:") and "Bash por primer comando" in informe


def test_grupo_sin_lecturas_de_codigo_se_imprime(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [uso_t("b", "Bash", c, command="ls"), res("b", "x" * 10, c)])
    informe = m.informe_lecturas(medir(m, mundo)[0], Counter(), False, [])
    assert "lecturas de código (Read): 0" in informe and "ls: calls=1" in informe


def test_bash_otros_y_codigo_por_bash_sin_ruta(m, mundo):
    c = mundo["cwd"]
    lineas = []
    for i in range(12):
        lineas += [uso_t(f"c{i}", "Bash", c, command=f"tool{i} arg"), res(f"c{i}", "x" * (i + 1), c)]
    lineas += [uso_t("k1", "Bash", c, command=f"cat {c}/{SENTINELA}/mod.py"), res("k1", "x" * 200, c),
               uso_t("k2", "Bash", c, command=f"sed -n 1,5p '{c}/{SENTINELA}/mod.go'"), res("k2", "x" * 100, c),
               uso_t("k3", "Bash", c, command=f"cat {c}/notas.md"), res("k3", "x" * 9, c),
               uso_t("k4", "Bash", c, command=f"grep x {c}/mod.py"), res("k4", "x" * 9, c)]
    escribir(mundo["sesion"], lineas)
    g, _ = medir(m, mundo)
    gr = list(g.values())[0]
    assert sorted(gr.bash_codigo) == [100, 200]
    informe = m.informe_lecturas(g, Counter(), False, [])
    assert "código leído por Bash: calls=2 chars=300" in informe and "otros: calls=" in informe
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(mundo["base"].parent)}
    p = subprocess.run([sys.executable, str(SCRIPT), "lecturas", "--dias", "1", "--rutas"], capture_output=True,
                       text=True, env=env)
    assert p.returncode == 0 and SENTINELA not in p.stdout and "mod.py" not in p.stdout


def test_repetida_lectura_con_error_no_marca_vista(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["sesion"], [
        uso("a", f"{c}/a.py", c, ts="2026-01-01T00:00:01Z"), res("a", "fallo", c, is_error=True),
        uso("b", f"{c}/a.py", c, ts="2026-01-01T00:00:03Z"), res("b", numerado(5), c),
        uso("d", f"{c}/a.py", c, ts="2026-01-01T00:00:05Z"), res("d", numerado(5), c)])
    assert [x.repetida for x in todas(medir(m, mundo)[0])] == [False, True]


def test_empate_de_instante_principal_antes_que_trabajador(m, mundo):
    c = mundo["cwd"]
    escribir(mundo["base"] / "p" / "s1" / "subagents" / "agent-1.jsonl",
             [uso("w", f"{c}/a.py", c, ts="2026-01-01T00:00:01Z"), res("w", numerado(5), c)])
    escribir(mundo["sesion"], [uso("a", f"{c}/a.py", c, ts="2026-01-01T00:00:01Z"), res("a", numerado(5), c)])
    lect = todas(medir(m, mundo)[0])
    assert {x.trabajador: x.repetida for x in lect} == {False: False, True: True}


def test_repos_desglose_por_extension(m, tmp_path):
    repo = tmp_path / "repo2"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for k, v in (("user.name", "t"), ("user.email", "t@local"), ("maintenance.auto", "false"), ("gc.auto", "0"),
                 ("commit.gpgsign", "false")):
        git(repo, "config", k, v)
    (repo / "a.py").write_text("x\n" * 600)
    (repo / "b.sql").write_text("x\n" * 1200)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "uno")
    with open(repo / "a.py", "a") as f:
        f.write("y\n" * 30)
    with open(repo / "b.sql", "a") as f:
        f.write("y\n" * 70)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "dos")
    r = m.medir_repo(str(repo), 30)
    assert r["ext"][".py"] == {"mas500": 1, "mas1000": 0, "anadidas": 630, "a500": 30}
    assert r["ext"][".sql"] == {"mas500": 1, "mas1000": 1, "anadidas": 1270, "a500": 70}
    texto = m.informe_repo(str(repo), r, 30, False)
    assert texto.index("  .sql:") < texto.index("  .py:")


@pytest.mark.parametrize("cmd,esperado", [
    ('R="a SENTINEL" mvn', "mvn"), ("FOO='p SENTINEL' cat x.py", "cat"),
    ("A='x y' B=SENTINEL git status", "git"), ("'/SENTINEL/my tool' x", "?"), ("echo 'sin cerrar", "?"),
])
def test_token_bash_no_filtra_texto_entre_comillas(m, cmd, esperado):
    tok = m.token_bash(cmd)
    assert tok == esperado and "SENTINEL" not in tok


@pytest.mark.parametrize("cmd,esperado", [
    ("FOO=$(echo SENTINEL) ls", "?"), ("FOO=`echo SENTINEL` ls", "?"), ("FOO=$(echo SENTINEL; x) ls", "?"),
    ("FOO=$(date) ls", "ls"), ("env -i A=SENTINEL git status", "git"), ("sudo -u SENTINEL ls", "ls"),
    ("sudo -E -g SENTINEL -- ls", "ls"), ("env -u SENTINEL -C /SENTINEL make", "make"), ("--SENTINEL x", "?"),
    ("echo $(echo SENTINEL)", "echo"),
])
def test_token_bash_sustituciones_y_flags(m, cmd, esperado):
    tok = m.token_bash(cmd)
    assert tok == esperado and "SENTINEL" not in tok


@pytest.mark.parametrize("cmd,esperado", [
    ("FOO=$(a)$(b SENTINEL) ls", "?"), ("FOO=${X:-SENTINEL x} ls", "?"), ("A=(SENTINEL x) ls", "?"),
    ('FOO="$(echo SENTINEL)" ls', "ls"), ("FOO=${X:-y} ls", "ls"),
    ("timeout --signal SENTINEL 5 ls", "ls"), ("timeout -k SENTINEL 5 ls", "ls"), ("timeout -s KILL 5 ls", "ls"),
    ("timeout -s KILL SENTINEL ls", "?"), ("timeout 2.5s ./mvnw test", "./mvnw"), ("timeout SENTINEL", "?"),
])
def test_token_bash_valores_partidos_y_timeout(m, cmd, esperado):
    tok = m.token_bash(cmd)
    assert tok == esperado and "SENTINEL" not in tok
