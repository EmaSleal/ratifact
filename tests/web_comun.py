"""Shared helpers and fixtures of the `ratifact web` tests: records written straight to disk, the projects used by
the inbox tests, a running server on a free port and raw HTTP requests with full control of Host."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import socket
import threading
from pathlib import Path

import pytest

from memoria_v1 import crear_memoria_v1
from ratifact import panel_servidor, registros
from ratifact.panel_datos import Aviso

HOY = dt.datetime(2026, 12, 19, 12, 0, 0)
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'")


def _registro(mem: Path, carpeta: str, nombre: str, meta: dict) -> Path:
    ruta = mem / carpeta / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    cabecera = "\n".join(f"{k}: {v}" for k, v in meta.items())
    ruta.write_text(f"---\n{cabecera}\n---\n# {meta.get('id', '')}\n", encoding="utf-8")
    return ruta


def _memoria_v2(mem: Path) -> Path:
    mem.mkdir(parents=True, exist_ok=True)
    (mem / "schema.json").write_text('{"version": 2, "content_language": "es"}\n', encoding="utf-8")
    return mem


def _agregar_proyecto(entorno, nombre: str, codigo: Path, mem: Path) -> None:
    config = Path(entorno["env"]["RATIFACT_CONFIG"])
    datos = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
    datos[nombre] = {"path": str(codigo), "memory": str(mem)}
    config.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@pytest.fixture
def hoy(monkeypatch):
    monkeypatch.setattr(registros, "_ahora", lambda: HOY)
    return HOY.date()


@pytest.fixture
def sano(srv, entorno, hoy):
    """Project 'sano' registered with the real tool, with records in every state that matters to the inbox."""
    repo = entorno["base"] / "sano" / "codigo"
    repo.mkdir(parents=True)
    assert not srv.register_project(name="sano", path=str(repo)).startswith("ERROR")
    mem = entorno["base"] / ".ratifact" / "sano"
    _registro(mem, "decisions", "ADR-001-propuesta.md",
              {"id": "ADR-001", "title": "Decisión propuesta", "status": "proposed", "date": "2026-12-01"})
    _registro(mem, "decisions", "ADR-002-aceptada.md",
              {"id": "ADR-002", "title": "Aceptada", "status": "accepted", "date": "2026-12-01"})
    _registro(mem, "tasks", "T-001-revision.md",
              {"id": "T-001", "title": "Tarea en revisión", "status": "in_review", "date": "2026-12-02"})
    _registro(mem, "tasks", "T-002-curso.md",
              {"id": "T-002", "title": "En curso", "status": "in_progress", "date": "2026-12-03"})
    _registro(mem, "pending", "P-001-vencida.md", {"id": "P-001", "title": "Espera vencida", "status": "open",
                                                   "date": "2026-11-01", "kind": "waiting", "review": "2026-12-18"})
    _registro(mem, "pending", "P-002-hoy.md", {"id": "P-002", "title": "Revisión hoy", "status": "open",
                                               "date": "2026-11-01", "kind": "waiting", "review": "2026-12-19"})
    _registro(mem, "pending", "P-003-accion.md", {"id": "P-003", "title": "Accionable", "status": "open",
                                                  "date": "2026-11-01", "kind": "actionable", "next": "x"})
    _registro(mem, "pending", "P-004-cerrada.md", {"id": "P-004", "title": "Cerrada", "status": "closed",
                                                   "date": "2026-11-01", "kind": "waiting", "review": "2026-12-01"})
    return mem


@pytest.fixture
def con_problemas(sano, entorno):
    """Next to 'sano': missing memory, damaged schema, v1 schema, newer schema, a non-UTF-8 record and a project
    whose code path does not exist (its memory is fine)."""
    base = entorno["base"]
    codigo = base / "codigo-existe"
    codigo.mkdir()
    _agregar_proyecto(entorno, "falta", codigo, base / ".ratifact" / "falta")
    danado = base / ".ratifact" / "danado"
    danado.mkdir(parents=True)
    (danado / "schema.json").write_text("{no es json", encoding="utf-8")
    _agregar_proyecto(entorno, "danado", codigo, danado)
    crear_memoria_v1(base / ".ratifact" / "viejo")
    _agregar_proyecto(entorno, "viejo", codigo, base / ".ratifact" / "viejo")
    futuro = _memoria_v2(base / ".ratifact" / "futuro")
    (futuro / "schema.json").write_text('{"version": 99}\n', encoding="utf-8")
    _registro(futuro, "decisions", "ADR-001-x.md", {"id": "ADR-001", "title": "Futura", "status": "proposed"})
    _agregar_proyecto(entorno, "futuro", codigo, futuro)
    ilegible = _memoria_v2(base / ".ratifact" / "ilegible")
    _registro(ilegible, "decisions", "ADR-001-buena.md", {"id": "ADR-001", "title": "Buena", "status": "proposed"})
    (ilegible / "decisions" / "ADR-002-mala.md").write_bytes(b"---\ntitle: \xff\xfe\n---\n")
    _agregar_proyecto(entorno, "ilegible", codigo, ilegible)
    sin_codigo = _memoria_v2(base / ".ratifact" / "sin_codigo")
    _registro(sin_codigo, "decisions", "ADR-007-y.md",
              {"id": "ADR-007", "title": "Sin código", "status": "proposed", "date": "2026-12-05"})
    _agregar_proyecto(entorno, "sin_codigo", base / "no-existe", sin_codigo)


AVISOS_ESPERADOS = [
    Aviso("danado", "schema file is damaged; check it with git log in the memory"),
    Aviso("falta", "memory folder not found"),
    Aviso("futuro", "memory schema v99 is newer than this ratifact supports (v2); upgrade ratifact"),
    Aviso("ilegible", "a record is not valid UTF-8 (decisions/ADR-002-mala.md); its records are not shown"),
    Aviso("viejo", "memory schema v1 is pending migration (not migrated here: open the project from a client "
                   "to migrate it)"),
]


@pytest.fixture
def puerto():
    s = panel_servidor.crear_servidor(0)
    hilo = threading.Thread(target=s.serve_forever, daemon=True)
    hilo.start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def _pedir(puerto: int, metodo: str = "GET", ruta: str = "/", host: str | None = "", version: str = "HTTP/1.1",
           timeout: float = 10):
    """Raw request (full control of Host) → (status, headers in lower case, body)."""
    lineas = [f"{metodo} {ruta} {version}"]
    if host is not None:
        lineas.append(f"Host: {host or f'127.0.0.1:{puerto}'}")
    lineas += ["Connection: close", "", ""]
    with socket.create_connection(("127.0.0.1", puerto), timeout=timeout) as c:
        c.sendall("\r\n".join(lineas).encode())
        datos = b""
        while (trozo := c.recv(65536)):
            datos += trozo
    cabeza, _, cuerpo = datos.partition(b"\r\n\r\n")
    primera, *resto = cabeza.decode("iso-8859-1").split("\r\n")
    cabeceras = {}
    for linea in resto:
        k, _, v = linea.partition(":")
        cabeceras.setdefault(k.strip().lower(), []).append(v.strip())
    return int(primera.split()[1]), cabeceras, cuerpo.decode("utf-8")


def _foto(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes() for p in sorted(raiz.rglob("*")) if p.is_file()}


def _inactivas(puerto: int, n: int) -> list[socket.socket]:
    return [socket.create_connection(("127.0.0.1", puerto), timeout=5) for _ in range(n)]


def _commit(mem: Path, cuando: str, mensaje: str = "cambio") -> None:
    """Commit everything in the memory with a fixed author and committer date (ISO 8601)."""
    env = {**os.environ, "GIT_AUTHOR_DATE": cuando, "GIT_COMMITTER_DATE": cuando}
    subprocess.run(["git", "-C", str(mem), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(mem), "commit", "-q", "--allow-empty", "-m", mensaje], check=True, env=env)


def _servir():
    """A server on a free port, started in a thread: (server, port). The caller shuts it down."""
    s = panel_servidor.crear_servidor(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, s.server_address[1]


def _proyecto_git(entorno, nombre: str, cuando: str | None = None, mensaje: str = "cambio") -> Path:
    """A v2 memory registered as `nombre` with its own git repository (and one commit if `cuando` is given)."""
    mem = _memoria_v2(entorno["base"] / ".ratifact" / nombre)
    subprocess.run(["git", "-C", str(mem), "init", "-q"], check=True)
    _agregar_proyecto(entorno, nombre, entorno["base"] / "no-existe", mem)
    if cuando:
        _commit(mem, cuando, mensaje)
    return mem
