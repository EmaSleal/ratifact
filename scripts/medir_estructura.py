#!/usr/bin/env python3
"""Independent measuring script (T-033): standard library only, never imports ratifact, never stores or prints
content. `lecturas` measures how much Claude Code context goes into Read calls on code files; `repos` measures the
size of code files in git repositories and how many lines get added to files that were already large.

    python3 scripts/medir_estructura.py lecturas --dias 14 [--base DIR] [--proyecto RUTA]... [--rutas]
    python3 scripts/medir_estructura.py repos RUTA... [--dias 30] [--rutas]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import statistics
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

EXT_CODIGO = frozenset({".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".vue", ".html", ".css", ".scss",
                        ".sql", ".go"})
CUBOS = ("<300", "300-500", "500-1000", "1000-2000", ">2000")
SIN_DATO = "sin dato"
CRITERIO = ("criterio de tamaño: lectura completa = líneas devueltas; lectura por rango = líneas actuales del "
            "archivo en disco; si el archivo ya no existe (lectura por rango) va a 'sin dato', aparte y fuera de "
            "los porcentajes")


def es_codigo(ruta: str) -> bool:
    return os.path.splitext(ruta)[1].lower() in EXT_CODIGO


def cubo(n: int) -> str:
    if n < 300:
        return CUBOS[0]
    if n < 500:
        return CUBOS[1]
    if n < 1000:
        return CUBOS[2]
    return CUBOS[3] if n <= 2000 else CUBOS[4]


def contar_lineas_bytes(datos: bytes) -> int:
    return datos.count(b"\n") + (1 if datos and not datos.endswith(b"\n") else 0)


def lineas_archivo(ruta: str) -> int | None:
    """Current line count of a file on disk (None if it cannot be read)."""
    n, ultimo = 0, b"\n"
    try:
        with open(ruta, "rb") as f:
            while True:
                bloque = f.read(1 << 20)
                if not bloque:
                    break
                n += bloque.count(b"\n")
                ultimo = bloque[-1:]
    except OSError:
        return None
    return n + (0 if ultimo == b"\n" else 1)


def directorio_base() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base).expanduser() if base else Path.home() / ".claude") / "projects"


# ---------------------------------------------------------------------------------------------- lecturas

@dataclass
class Lect:                      # a Read tool_use
    ruta: str
    completa: bool
    trabajador: bool
    cwd: str | None
    rama: str | None
    orden: tuple


@dataclass
class Res:                       # a tool_result: only lengths are kept
    chars: int
    lineas: int
    error: bool
    cwd: str | None
    rama: str | None


@dataclass
class Uso:                       # any tool_use: only the tool name and, for Bash, the command token (never the command)
    nombre: str
    token: str | None = None
    codigo: bool = False         # Bash only: cat/sed/head/tail/less naming a code file


@dataclass
class Sesion:
    cwd: str | None = None
    usos: dict = field(default_factory=dict)
    lecturas: dict = field(default_factory=dict)
    resultados: dict = field(default_factory=dict)


@dataclass
class Lectura:
    chars: int
    cubo: str
    completa: bool
    repetida: bool
    trabajador: bool
    ruta: str


@dataclass
class Grupo:
    lecturas: list = field(default_factory=list)
    total_chars: int = 0
    por_tool: dict = field(default_factory=dict)      # category -> [chars per result]
    por_bash: dict = field(default_factory=dict)      # command token -> [chars per result]
    bash_codigo: list = field(default_factory=list)   # chars per Bash result that read a code file


def _medida(contenido) -> tuple[int, int]:
    """(characters, lines) of a tool_result content; the text itself is dropped right away."""
    if isinstance(contenido, str):
        return len(contenido), len(contenido.splitlines())
    if isinstance(contenido, list):
        c = l = 0
        for b in contenido:
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                c += len(b["text"])
                l += len(b["text"].splitlines())
        return c, l
    return 0, 0


def _str(v) -> str | None:
    return v if isinstance(v, str) and v else None


_PREFIJOS_SIMPLES = {"npx", "command", "exec", "time", "nohup"}
_FLAGS_CON_ARG = {"sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U"}, "env": {"-u", "-C"}}
_LECTORES = {"cat", "sed", "head", "tail", "less"}


def _segmentos(c: str) -> list[str]:
    """Split on `&&`, `||`, `;` and newlines outside quotes (a single `|` or `&` does not split)."""
    out, cur, comilla, i = [], [], None, 0
    while i < len(c):
        ch = c[i]
        if ch == "\\" and comilla != "'" and i + 1 < len(c):
            cur.append(c[i:i + 2])
            i += 2
            continue
        if comilla:
            if ch == comilla:
                comilla = None
        elif ch in "\"'":
            comilla = ch
        elif ch in ";\n" or c[i:i + 2] in ("&&", "||"):
            out.append("".join(cur))
            cur = []
            i += 1 if ch in ";\n" else 2
            continue
        cur.append(ch)
        i += 1
    out.append("".join(cur))
    return out


_OMITIDOS = {"cd", "pushd", "export", "set"}


def _primero(t: list[str]) -> int:
    """Index of the first real word after VAR=value, sudo, npx, uv run, timeout N... (len(t) if none)."""
    i = 0
    while i < len(t):
        w = t[i]
        if re.match(r"^[A-Za-z_]\w*=", w):
            # a value split across words (unquoted $(a b), ${X:-a b}, (a b), `a b`) would leak a fragment: give up
            if w.count("(") != w.count(")") or w.count("{") != w.count("}") or w.count("`") % 2:
                raise ValueError("assignment value split across words")
            i += 1
        elif w in _PREFIJOS_SIMPLES:
            i += 1
        elif w in _FLAGS_CON_ARG:
            i += 1
            while i < len(t) and t[i].startswith("-"):
                i += 2 if t[i] in _FLAGS_CON_ARG[w] else 1
        elif w == "uv" and i + 1 < len(t) and t[i + 1] == "run":
            i += 2
            while i < len(t) and t[i].startswith("-"):
                i += 2 if t[i] in ("--with", "--project", "--python", "--directory", "--extra", "-p", "-w") else 1
        elif w == "timeout":
            i += 1
            while i < len(t) and t[i].startswith("-"):           # -s/-k/--signal/--kill-after take a value
                i += 2 if t[i] in ("-s", "-k", "--signal", "--kill-after") else 1
            if i < len(t) and re.match(r"^\d+(\.\d+)?[smhd]?$", t[i]):
                i += 1
            else:
                raise ValueError("timeout without a duration")
        else:
            break
    return i


def token_bash(comando) -> str:
    """First word of a Bash command: the command is split into simple-command segments (&&, ||, ;, newline);
    segments that are empty, pure assignments or start with cd/pushd/export/set are skipped, and prefixes
    (VAR=value, uv run, npx, sudo, timeout N...) are skipped. Only that token is ever kept; a path is reduced to its
    basename unless it is `./x`. If only cd/pushd segments exist the token is `cd`."""
    if not isinstance(comando, str):
        return "?"
    hubo_cd = False
    for seg in _segmentos(comando.strip()):
        try:
            t = shlex.split(re.sub(r"^[\s({]+", "", seg), posix=True)     # quote-aware: no fragments of quoted text
            i = _primero(t)
        except ValueError:
            return "?"
        if i >= len(t):
            continue
        w = t[i].strip("\"'`(){};|&")
        if w in _OMITIDOS:
            hubo_cd = hubo_cd or w in ("cd", "pushd")
            continue
        if not w:
            continue
        if w.startswith("/") or ("/" in w and not w.startswith("./")):
            w = os.path.basename(w)
        return w if re.fullmatch(r"\.?/?[\w.+@-]{1,40}", w) and not w.startswith("-") else "?"
    return "cd" if hubo_cd else "?"


def bash_lee_codigo(comando, token: str) -> bool:
    if token not in _LECTORES or not isinstance(comando, str):
        return False
    return any(os.path.splitext(w.strip("\"'`;|&<>()"))[1].lower() in EXT_CODIGO for w in comando.split())


def categoria(nombre: str | None) -> str:
    if nombre in ("Read", "Bash", "Grep", "Glob"):
        return nombre
    if nombre in ("Edit", "Write", "MultiEdit"):
        return "Edit/Write"
    if nombre in ("Task", "Agent"):
        return "Task/Agent"
    if nombre and nombre.startswith("mcp__") and nombre.count("__") >= 2:
        return "mcp:" + nombre.split("__")[1]
    return "otros"


def _linea(d: dict, es_sub: bool, s: Sesion, orden: tuple, omit: Counter) -> None:
    if s.cwd is None:
        s.cwd = _str(d.get("cwd"))
    msg = d.get("message")
    contenido = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(contenido, list):
        return
    trabajador = es_sub or d.get("isSidechain") is True
    for it in contenido:
        if not isinstance(it, dict):
            continue
        tipo = it.get("type")
        if tipo == "tool_use":
            ident, nombre, inp = _str(it.get("id")), _str(it.get("name")), it.get("input")
            if ident and nombre and ident not in s.usos:
                if nombre == "Bash":
                    cmd = inp.get("command") if isinstance(inp, dict) else None
                    tok = token_bash(cmd)
                    s.usos[ident] = Uso(nombre, tok, bash_lee_codigo(cmd, tok))
                else:
                    s.usos[ident] = Uso(nombre)
        if tipo == "tool_use" and it.get("name") == "Read":
            ident = _str(it.get("id"))
            inp = it.get("input")
            ruta = _str(inp.get("file_path")) if isinstance(inp, dict) else None
            if ident is None or ruta is None:
                omit["lineas"] += 1
                continue
            if ident not in s.lecturas:
                completa = inp.get("offset") is None and inp.get("limit") is None
                s.lecturas[ident] = Lect(ruta, completa, trabajador, _str(d.get("cwd")), _str(d.get("gitBranch")),
                                         (orden[0], trabajador, orden[1]))   # ties: main file before workers
        elif tipo == "tool_result":
            ident = _str(it.get("tool_use_id"))
            if ident is None:
                omit["lineas"] += 1
                continue
            if ident not in s.resultados:
                chars, lineas = _medida(it.get("content"))
                s.resultados[ident] = Res(chars, lineas, it.get("is_error") is True, _str(d.get("cwd")),
                                          _str(d.get("gitBranch")))


def cargar_sesiones(base: Path, dias: float, omit: Counter) -> list[Sesion]:
    desde = time.time() - dias * 86400
    sesiones: dict[Path, Sesion] = {}
    secuencia = 0
    for ruta in sorted(base.glob("**/*.jsonl")):
        try:
            if ruta.stat().st_mtime < desde:
                continue
        except OSError:
            omit["archivos"] += 1
            continue
        es_sub = ruta.parent.name == "subagents" and ruta.name.startswith("agent-")
        s = sesiones.setdefault(ruta.parent.parent if es_sub else ruta.with_suffix(""), Sesion())
        try:
            with ruta.open(encoding="utf-8", errors="replace") as f:
                for linea in f:
                    secuencia += 1
                    try:
                        d = json.loads(linea)
                    except (ValueError, RecursionError):
                        omit["lineas"] += 1
                        continue
                    if not isinstance(d, dict):
                        omit["lineas"] += 1
                        continue
                    ts = d.get("timestamp")
                    _linea(d, es_sub, s, (ts if isinstance(ts, str) else "", secuencia), omit)
        except OSError:
            omit["archivos"] += 1
    return list(sesiones.values())


def _dentro(ruta: str, raiz: str) -> bool:
    return ruta == raiz or ruta.startswith(raiz.rstrip("/") + "/")


def _proyecto(cwd: str | None, proyectos: list[str]) -> str | None:
    if not proyectos:
        return cwd or "?"
    if cwd:
        for p in proyectos:
            if _dentro(cwd, p):
                return p
    return None


def agrupar(sesiones: list[Sesion], proyectos: list[str]) -> dict:
    """{(project, branch): Grupo}"""
    grupos: dict = {}
    cache_lineas: dict = {}

    def grupo(cwd, rama, s):
        p = _proyecto(cwd or s.cwd, proyectos)
        return None if p is None else grupos.setdefault((p, rama or "?"), Grupo())

    for s in sesiones:
        for ident, r in s.resultados.items():
            g = grupo(r.cwd, r.rama, s)
            if g is not None:
                g.total_chars += r.chars
                u = s.usos.get(ident)
                g.por_tool.setdefault(categoria(u.nombre if u else None), []).append(r.chars)
                if u and u.nombre == "Bash":
                    g.por_bash.setdefault(u.token or "?", []).append(r.chars)
                    if u.codigo:
                        g.bash_codigo.append(r.chars)
        vistas: set = set()
        for ident, l in sorted(s.lecturas.items(), key=lambda kv: kv[1].orden):
            r = s.resultados.get(ident)
            if r is None or r.error:          # a failed or unanswered Read does not mark the path as seen
                continue
            repetida = l.ruta in vistas
            vistas.add(l.ruta)
            if not es_codigo(l.ruta):
                continue
            g = grupo(l.cwd, l.rama, s)
            if g is None:
                continue
            ruta_abs = l.ruta if os.path.isabs(l.ruta) else os.path.join(l.cwd or s.cwd or "", l.ruta)
            if l.completa:
                tam = r.lineas
            else:
                if ruta_abs not in cache_lineas:
                    cache_lineas[ruta_abs] = lineas_archivo(ruta_abs)
                tam = cache_lineas[ruta_abs]
            g.lecturas.append(Lectura(r.chars, SIN_DATO if tam is None else cubo(tam), l.completa, repetida,
                                      l.trabajador, ruta_abs))
    return grupos


def _est(v: list[int]) -> str:
    if not v:
        return "calls=0 chars=0"
    return f"calls={len(v)} chars={sum(v)} media={statistics.mean(v):.0f} mediana={statistics.median(v):.0f}"


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


def _desglose(g: Grupo) -> list[str]:
    out = [f"tool_result por herramienta (total {g.total_chars} chars):"]
    for k, v in sorted(g.por_tool.items(), key=lambda kv: -sum(kv[1])):
        out.append(f"  {k}: {_est(v)} ({_pct(sum(v), g.total_chars)})")
    if g.por_bash:
        tot = sum(sum(v) for v in g.por_bash.values())
        ord_ = sorted(g.por_bash.items(), key=lambda kv: -sum(kv[1]))
        out.append("Bash por primer comando (top 10):")
        for k, v in ord_[:10]:
            out.append(f"  {k}: calls={len(v)} chars={sum(v)} ({_pct(sum(v), tot)}) media={statistics.mean(v):.0f} "
                       f"max={max(v)}")
        resto = [c for _, v in ord_[10:] for c in v]
        if resto:
            out.append(f"  otros: calls={len(resto)} chars={sum(resto)} ({_pct(sum(resto), tot)}) "
                       f"media={statistics.mean(resto):.0f} max={max(resto)}")
    return out


def informe_lecturas(grupos: dict, omit: Counter, rutas: bool, proyectos: list[str]) -> str:
    out = [CRITERIO]
    if not grupos:
        out.append("sin lecturas de código en el periodo")
    for (proy, rama) in sorted(grupos, key=lambda k: (k[0], k[1])):
        g = grupos[(proy, rama)]
        if not g.lecturas and not g.total_chars:
            continue
        con = [x for x in g.lecturas if x.cubo != SIN_DATO]
        sin = [x for x in g.lecturas if x.cubo == SIN_DATO]
        total = sum(x.chars for x in con)
        out.append("")
        out.append(f"== {os.path.basename(proy.rstrip('/')) or proy} | rama {rama} ==")
        codigo = total
        if not g.lecturas:
            out.append("lecturas de código (Read): 0")
        else:
            out.append(f"lecturas de código (Read): {_est([x.chars for x in g.lecturas])}")
            out.append(f"sin dato (fuera de %): {_est([x.chars for x in sin])}")
            out.append(f"código leído / todos los tool_result: {codigo} / {g.total_chars} = "
                       f"{_pct(codigo, g.total_chars)}")
        bc = sum(g.bash_codigo)
        out.append(f"código leído por Bash: calls={len(g.bash_codigo)} chars={bc} ({_pct(bc, g.total_chars)} del total)")
        out += _desglose(g)
        if not g.lecturas:
            continue
        out.append("por tamaño de archivo (líneas):")
        for c in CUBOS:
            v = [x.chars for x in con if x.cubo == c]
            out.append(f"  {c:>9}: {_est(v)} ({_pct(sum(v), total)} de chars)")
        for titulo, filtro in (("completas", lambda x: x.completa), ("por rango", lambda x: not x.completa),
                               ("repetidas", lambda x: x.repetida), ("principal", lambda x: not x.trabajador),
                               ("trabajadores", lambda x: x.trabajador)):
            v = [x.chars for x in con if filtro(x)]
            out.append(f"{titulo:>12}: {_est(v)} ({_pct(sum(v), codigo)} de chars)")
        if rutas:
            por_ruta: Counter = Counter()
            for x in g.lecturas:
                por_ruta[x.ruta] += x.chars
            out.append("top 10 rutas por chars leídos:")
            for ruta, c in por_ruta.most_common(10):
                rel = os.path.relpath(ruta, proy) if _dentro(ruta, proy) else ruta
                out.append(f"  {c} {rel}")
    out.append("")
    out.append(f"omitidas: {omit['lineas']} líneas, {omit['archivos']} archivos")
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------- repos

def _git(repo: str, *args: str) -> bytes:
    p = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=false", *args], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[:200])
    return p.stdout


def _percentil(v: list[int], p: int) -> int:
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)] if v else 0


class _LectorGit:
    """Line count of `<rev>:<path>` through one `git cat-file --batch` process."""

    def __init__(self, repo: str):
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def lineas(self, rev: str, ruta: str) -> int:
        self.p.stdin.write(f"{rev}:{ruta}\n".encode())
        self.p.stdin.flush()
        cab = self.p.stdout.readline().split()
        if len(cab) != 3 or cab[1] != b"blob":
            return 0
        datos = self.p.stdout.read(int(cab[2]))
        self.p.stdout.read(1)
        return contar_lineas_bytes(datos)

    def cerrar(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


def medir_repo(repo: str, dias: int, omit: Counter | None = None) -> dict:
    omit = omit if omit is not None else Counter()
    repo = str(Path(repo).resolve())
    tam: list[tuple[int, str]] = []
    for r in _git(repo, "ls-files", "-z").decode("utf-8", "replace").split("\0"):
        if r and es_codigo(r):
            n = lineas_archivo(os.path.join(repo, r))
            if n is None:
                omit["archivos"] += 1
            else:
                tam.append((n, r))
    lin = sorted(n for n, _ in tam)
    res = {"archivos": len(tam), "p50": _percentil(lin, 50), "p90": _percentil(lin, 90), "max": lin[-1] if lin else 0,
           "mas500": sum(n > 500 for n in lin), "mas1000": sum(n > 1000 for n in lin),
           "mayores": sorted(tam, reverse=True)[:10], "commits": 0, "anadidas": 0, "a500": 0, "a1000": 0, "ext": {}}
    ext = res["ext"]

    def e(r):
        return ext.setdefault(os.path.splitext(r)[1].lower(), {"mas500": 0, "mas1000": 0, "anadidas": 0, "a500": 0})

    for n, r in tam:
        x = e(r)
        x["mas500"] += n > 500
        x["mas1000"] += n > 1000
    try:
        log = _git(repo, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames", "--numstat",
                   f"--since={dias}.days.ago", "--format=%x01%H %P").decode("utf-8", "replace")
    except RuntimeError:
        omit["archivos"] += 1
        return res
    lector = _LectorGit(repo)
    try:
        padre = None
        for linea in log.splitlines():
            if linea.startswith("\x01"):
                partes = linea[1:].split()
                padre = partes[1] if len(partes) > 1 else None
                res["commits"] += 1
                continue
            campos = linea.split("\t")
            if len(campos) != 3 or not campos[0].isdigit() or not es_codigo(campos[2]):
                if linea.strip() and len(campos) != 3:
                    omit["lineas"] += 1
                continue
            añadidas = int(campos[0])
            antes = lector.lineas(padre, campos[2]) if padre else 0
            res["anadidas"] += añadidas
            e(campos[2])["anadidas"] += añadidas
            if antes > 500:
                res["a500"] += añadidas
                e(campos[2])["a500"] += añadidas
            if antes > 1000:
                res["a1000"] += añadidas
    finally:
        lector.cerrar()
    return res


def informe_repo(repo: str, r: dict, dias: int, rutas: bool) -> str:
    out = [f"== repo {os.path.basename(str(Path(repo).resolve()))} ==",
           f"archivos de código: {r['archivos']} | líneas p50={r['p50']} p90={r['p90']} max={r['max']} | "
           f">500: {r['mas500']} | >1000: {r['mas1000']}",
           f"últimos {dias} días (first-parent de HEAD): commits={r['commits']} | líneas añadidas a código="
           f"{r['anadidas']} | a archivos con >500 antes: {r['a500']} ({_pct(r['a500'], r['anadidas'])}) | "
           f">1000 antes: {r['a1000']} ({_pct(r['a1000'], r['anadidas'])})"]
    out.append("por extensión (ordenado por líneas añadidas a archivos >500):")
    for k, x in sorted(r["ext"].items(), key=lambda kv: (-kv[1]["a500"], -kv[1]["mas500"], kv[0])):
        out.append(f"  {k}: archivos >500={x['mas500']} >1000={x['mas1000']} añadidas={x['anadidas']} "
                   f"añadidas a >500 antes={x['a500']}")
    if rutas:
        out.append("10 archivos más grandes:")
        out += [f"  {n} {p}" for n, p in r["mayores"]]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("lecturas", help="Read calls on code in Claude Code transcripts")
    a.add_argument("--dias", type=float, required=True)
    a.add_argument("--base")
    a.add_argument("--proyecto", action="append", default=[])
    a.add_argument("--rutas", action="store_true")
    b = sub.add_parser("repos", help="code file sizes and lines added to large files")
    b.add_argument("repos", nargs="+")
    b.add_argument("--dias", type=int, default=30)
    b.add_argument("--rutas", action="store_true")
    args = ap.parse_args(argv)
    omit: Counter = Counter()
    if args.cmd == "lecturas":
        base = Path(args.base).expanduser() if args.base else directorio_base()
        proyectos = [str(Path(p).expanduser().resolve()) for p in args.proyecto]
        grupos = agrupar(cargar_sesiones(base, args.dias, omit), proyectos)
        print(informe_lecturas(grupos, omit, args.rutas, proyectos))
        return 0
    for repo in args.repos:
        try:
            print(informe_repo(repo, medir_repo(repo, args.dias, omit), args.dias, args.rutas))
        except (RuntimeError, OSError) as e:
            print(f"== repo {os.path.basename(repo)} ==\nno medible: {e}")
    print(f"omitidas: {omit['lineas']} líneas, {omit['archivos']} archivos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
