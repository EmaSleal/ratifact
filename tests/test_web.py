"""`ratifact web`: read-only local inbox across every registered project (proposed decisions, tasks in review and
waiting items past their review date), served only on 127.0.0.1."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from memoria_v1 import crear_memoria_v1
from ratifact import cli, panel_datos, panel_html, panel_servidor, registros
from ratifact.panel_datos import Aviso, Fila

HOY = dt.datetime(2026, 12, 19, 12, 0, 0)
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'; "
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


# ───────────────────────── data ─────────────────────────

def test_bandeja_tres_grupos_solo_estados_que_esperan(sano, hoy):
    b = panel_datos.bandeja(hoy)
    assert b.decisiones == [Fila("sano", "ADR-001", "Decisión propuesta", "2026-12-01")]
    assert b.tareas == [Fila("sano", "T-001", "Tarea en revisión", "2026-12-02")]
    assert b.pendientes == [Fila("sano", "P-001", "Espera vencida", "2026-12-18")]
    assert b.avisos == [] and b.error_config == "" and b.proyectos == 1


def test_bandeja_lee_del_disco_en_cada_llamada(sano, hoy):
    assert [f.id for f in panel_datos.bandeja(hoy).tareas] == ["T-001"]
    _registro(sano, "tasks", "T-002-curso.md",
              {"id": "T-002", "title": "En curso", "status": "in_review", "date": "2026-12-03"})
    assert [f.id for f in panel_datos.bandeja(hoy).tareas] == ["T-001", "T-002"]


def test_proyectos_con_problemas_se_nombran_con_su_motivo(con_problemas, hoy):
    b = panel_datos.bandeja(hoy)
    assert b.avisos == AVISOS_ESPERADOS
    assert b.decisiones == [Fila("sano", "ADR-001", "Decisión propuesta", "2026-12-01"),
                            Fila("sin_codigo", "ADR-007", "Sin código", "2026-12-05")]
    assert b.tareas == [Fila("sano", "T-001", "Tarea en revisión", "2026-12-02")]
    assert b.proyectos == 7


def test_sin_projects_json(entorno, srv):
    b = panel_datos.bandeja(dt.date(2026, 12, 19))
    assert b.error_config == (f"No configuration file found at {entorno['env']['RATIFACT_CONFIG']}. "
                              "Register a project from a client first.")


def test_projects_json_invalido(entorno, srv):
    Path(entorno["env"]["RATIFACT_CONFIG"]).write_text("{roto", encoding="utf-8")
    b = panel_datos.bandeja(dt.date(2026, 12, 19))
    assert b.error_config == (f"The configuration file {entorno['env']['RATIFACT_CONFIG']} could not be read "
                              "(JSONDecodeError); fix it and reload the page.")


# ───────────────────────── server ─────────────────────────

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


def test_pagina_muestra_grupos_totales_y_filas(sano, puerto):
    estado, cab, cuerpo = _pedir(puerto)
    assert estado == 200
    assert cab["content-type"] == ["text/html; charset=utf-8"]
    assert cab["content-security-policy"] == [CSP]
    assert "<h2>Proposed decisions (1)</h2>" in cuerpo
    assert ('<tr><td>sano</td><td class="id">ADR-001</td><td>Decisión propuesta</td>'
            '<td class="fecha">2026-12-01</td></tr>') in cuerpo
    assert "<h2>Tasks in review (1)</h2>" in cuerpo
    assert ('<tr><td>sano</td><td class="id">T-001</td><td>Tarea en revisión</td>'
            '<td class="fecha">2026-12-02</td></tr>') in cuerpo
    assert "<h2>Waiting items past their review date (1)</h2>" in cuerpo
    assert "<th>Review</th>" in cuerpo
    assert ('<tr><td>sano</td><td class="id">P-001</td><td>Espera vencida</td>'
            '<td class="fecha">2026-12-18</td></tr>') in cuerpo
    for oculto in ("ADR-002", "T-002", "P-002", "P-003", "P-004"):
        assert oculto not in cuerpo
    assert "Projects not read" not in cuerpo


def test_grupo_vacio_lo_dice(sano, puerto):
    for nombre in ("P-001-vencida.md",):
        (sano / "pending" / nombre).unlink()
    (sano / "tasks" / "T-001-revision.md").unlink()
    _, _, cuerpo = _pedir(puerto)
    assert '<h2>Tasks in review (0)</h2>\n<p class="vacio">No tasks in review.</p>' in cuerpo
    assert ('<h2>Waiting items past their review date (0)</h2>\n'
            '<p class="vacio">No waiting items past their review date.</p>') in cuerpo


def test_la_siguiente_carga_refleja_el_disco(sano, puerto):
    assert "T-002" not in _pedir(puerto)[2]
    _registro(sano, "tasks", "T-002-curso.md",
              {"id": "T-002", "title": "Ahora en revisión", "status": "in_review", "date": "2026-12-03"})
    cuerpo = _pedir(puerto)[2]
    assert "<h2>Tasks in review (2)</h2>" in cuerpo
    assert '<td class="id">T-002</td><td>Ahora en revisión</td>' in cuerpo


def test_pagina_con_proyectos_con_problemas(con_problemas, puerto):
    estado, _, cuerpo = _pedir(puerto)
    assert estado == 200
    assert "<h2>Projects not read (5)</h2>" in cuerpo
    for a in AVISOS_ESPERADOS:
        assert f"<li><strong>{a.proyecto}</strong>: {panel_html._e(a.motivo)}</li>" in cuerpo
    assert "2 of 7 projects read." in cuerpo
    assert "<h2>Proposed decisions (2)</h2>" in cuerpo
    assert '<td>sin_codigo</td><td class="id">ADR-007</td>' in cuerpo


@pytest.mark.parametrize("contenido", [None, "{roto"])
def test_config_ausente_o_invalida_mensaje_claro(entorno, srv, puerto, contenido):
    if contenido is not None:
        Path(entorno["env"]["RATIFACT_CONFIG"]).write_text(contenido, encoding="utf-8")
    estado, _, cuerpo = _pedir(puerto)
    assert estado == 200
    assert '<p class="avisos">' in cuerpo and "configuration file" in cuerpo
    assert "Traceback" not in cuerpo


def test_error_interno_sin_traceback(sano, puerto, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("secreto interno")
    monkeypatch.setattr(panel_datos, "bandeja", falla)
    estado, _, cuerpo = _pedir(puerto)
    assert estado == 500
    assert "Internal error while reading the memories." in cuerpo
    assert "Traceback" not in cuerpo and "secreto" not in cuerpo


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_solo_get_y_head(sano, puerto, metodo):
    estado, cab, cuerpo = _pedir(puerto, metodo)
    assert estado == 405
    assert cab["allow"] == ["GET, HEAD"]
    assert "sano" not in cuerpo


def test_head_sin_cuerpo(sano, puerto):
    estado, cab, cuerpo = _pedir(puerto, "HEAD")
    assert estado == 200 and cuerpo == "" and int(cab["content-length"][0]) > 0


def test_ruta_desconocida_404(sano, puerto):
    estado, _, cuerpo = _pedir(puerto, ruta="/otra")
    assert estado == 404 and "sano" not in cuerpo


@pytest.mark.parametrize("host", ["evil.example:{p}", "127.0.0.1", "127.0.0.1:1", "localhost", "[::1]:{p}",
                                  "127.0.0.1:{p}.evil.example"])
def test_host_ajeno_403_sin_datos(sano, puerto, host):
    estado, cab, cuerpo = _pedir(puerto, host=host.format(p=puerto))
    assert estado == 403
    assert "sano" not in cuerpo and "ADR-001" not in cuerpo
    assert cab["content-security-policy"] == [CSP]


def test_sin_host_403(sano, puerto):
    estado, _, cuerpo = _pedir(puerto, host=None, version="HTTP/1.0")
    assert estado == 403 and "sano" not in cuerpo


def test_localhost_con_puerto_se_acepta(sano, puerto):
    assert _pedir(puerto, host=f"localhost:{puerto}")[0] == 200


def test_sin_cabeceras_cors(sano, puerto):
    for metodo, host in (("GET", ""), ("OPTIONS", ""), ("GET", "evil.example")):
        _, cab, _ = _pedir(puerto, metodo, host=host)
        assert not [k for k in cab if k.startswith("access-control-")]


def test_escucha_solo_en_127_0_0_1_sin_opcion_de_direccion(capsys):
    s = panel_servidor.crear_servidor(0)
    try:
        assert s.server_address[0] == "127.0.0.1"
    finally:
        s.server_close()
    for opcion in ("--host", "--bind", "--address"):
        with pytest.raises(SystemExit) as e:
            cli._parser().parse_args(["web", opcion, "0.0.0.0"])
        assert e.value.code == 2


def test_texto_de_registros_y_config_se_escapa(sano, entorno, puerto):
    _registro(sano, "decisions", "ADR-003-xss.md",
              {"id": "ADR-003", "title": "<script>alert(1)</script>", "status": "proposed", "date": "2026-12-01"})
    _registro(sano, "tasks", "T-003-comillas.md",
              {"id": "T-003", "title": "Tom & \"Jerry\" 'x'", "status": "in_review", "date": "2026-12-01"})
    otra = _memoria_v2(entorno["base"] / ".ratifact" / "raro")
    _registro(otra, "decisions", "ADR-001-z.md", {"id": "ADR-001", "title": "z", "status": "proposed"})
    _agregar_proyecto(entorno, "<b>raro</b>", entorno["base"] / "no-existe", otra)
    _, _, cuerpo = _pedir(puerto)
    assert "<td>&lt;script&gt;alert(1)&lt;/script&gt;</td>" in cuerpo
    assert "<td>Tom &amp; &quot;Jerry&quot; &#x27;x&#x27;</td>" in cuerpo
    assert "<td>&lt;b&gt;raro&lt;/b&gt;</td>" in cuerpo
    assert "<script" not in cuerpo and "<b>" not in cuerpo


def test_pagina_sin_javascript_ni_recursos_de_red(sano, puerto):
    cuerpo = _pedir(puerto)[2]
    assert not re.search(r"<script|<link|<img|<iframe|\bsrc=|\bhref=|https?://|@import|url\(|\bon\w+=", cuerpo)


# ───────────────────────── read-only ─────────────────────────

def _foto(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes() for p in sorted(raiz.rglob("*")) if p.is_file()}


def test_ninguna_ruta_escribe_nada(con_problemas, entorno, monkeypatch):
    """Every file of every memory (with .git), projects.json and settings.json is identical byte for byte after all
    routes, and no file appears (.lock, telemetry, running-server record), v1 memory included."""
    monkeypatch.setenv("XDG_STATE_HOME", str(entorno["tmp"] / "state"))
    (Path(entorno["env"]["RATIFACT_CONFIG"]).parent / "settings.json").write_text('{"delegation": "off"}\n')
    antes = _foto(entorno["tmp"])
    assert any(k.startswith("Projects/.ratifact/viejo/.git/") for k in antes)
    assert "Projects/.ratifact/viejo/esquema.json" in antes and "settings.json" in antes
    s = panel_servidor.crear_servidor(0)
    hilo = threading.Thread(target=s.serve_forever, daemon=True)
    hilo.start()
    p = s.server_address[1]
    try:
        estados = [_pedir(p, m)[0] for m in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")]
        estados += [_pedir(p, ruta="/no")[0], _pedir(p, host="evil.example")[0],
                    _pedir(p, host=None, version="HTTP/1.0")[0]]
    finally:
        s.shutdown()
        s.server_close()
    assert estados == [200, 200, 405, 405, 405, 405, 405, 404, 403, 403]
    assert _foto(entorno["tmp"]) == antes


# ───────────────────────── CLI ─────────────────────────

def test_help_lista_web():
    ayuda = cli._parser().format_help()
    assert "{serve,install,report,doctor,upgrade,web}" in ayuda
    assert re.search(r"^\s+web\s+read-only local inbox", ayuda, re.M)


def test_puerto_ocupado_mensaje_de_una_linea(capsys):
    ocupado = socket.socket()
    ocupado.bind(("127.0.0.1", 0))
    ocupado.listen()
    numero = ocupado.getsockname()[1]
    try:
        with pytest.raises(SystemExit) as e:
            cli.main(["web", "--port", str(numero)])
    finally:
        ocupado.close()
    assert e.value.code == 1
    assert capsys.readouterr().err == (f"ratifact web: port {numero} is already in use; "
                                       "choose another one with --port.\n")


def test_imprime_url_y_ctrl_c_termina_sin_traceback(monkeypatch, capsys):
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: pytest.fail("the browser must not be opened"))

    def interrumpir(self, *a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(panel_servidor.HTTPServer, "serve_forever", interrumpir)
    with pytest.raises(SystemExit) as e:
        cli.main(["web", "--port", "0"])
    assert e.value.code == 0
    salida = capsys.readouterr()
    assert re.fullmatch(r"ratifact web: serving the read-only inbox at http://127\.0\.0\.1:\d+/ \(Ctrl\+C to stop\)\n"
                        r"\nratifact web: stopped\.\n", salida.out)
    assert salida.err == ""


@pytest.mark.parametrize("valor", ["-1", "65536", "abc"])
def test_puerto_invalido(valor, capsys):
    with pytest.raises(SystemExit) as e:
        cli._parser().parse_args(["web", "--port", valor])
    assert e.value.code == 2


# ───────────────────────── structure ─────────────────────────

@pytest.mark.parametrize("modulo", [panel_datos, panel_html, panel_servidor])
def test_modulos_nuevos_no_superan_300_lineas(modulo):
    assert len(Path(modulo.__file__).read_text(encoding="utf-8").splitlines()) <= 300


# ───────────────────────── idle connections, time limit, hang-ups, Ctrl+C ─────────────────────────

def _inactivas(puerto: int, n: int) -> list[socket.socket]:
    return [socket.create_connection(("127.0.0.1", puerto), timeout=5) for _ in range(n)]


@pytest.mark.parametrize("n", [1, 4])
def test_conexiones_inactivas_no_bloquean_la_pagina(sano, puerto, n):
    abiertas = _inactivas(puerto, n)
    try:
        inicio = time.perf_counter()
        estado, _, cuerpo = _pedir(puerto, timeout=1)
        assert time.perf_counter() - inicio < 1
        assert estado == 200 and "<h2>Proposed decisions (1)</h2>" in cuerpo
    finally:
        for s in abiertas:
            s.close()


@pytest.mark.parametrize("envio", [b"", b"GET / HTTP/1.1\r\nHost: 127.0.0.1"])
def test_peticion_incompleta_se_cierra_tras_el_tiempo_limite(sano, envio, capfd):
    s = panel_servidor.crear_servidor(0, tiempo_limite=0.3)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = socket.create_connection(("127.0.0.1", s.server_address[1]), timeout=3)
        c.sendall(envio)
        inicio = time.perf_counter()
        assert c.recv(1024) == b""                       # closed by the server, no response
        assert 0.2 < time.perf_counter() - inicio < 2
        c.close()
    finally:
        s.shutdown()
        s.server_close()
    assert capfd.readouterr().err == ""


def test_tiempo_limite_fijo_por_defecto():
    s = panel_servidor.crear_servidor(0)
    try:
        assert panel_servidor.TIEMPO_LIMITE == 10.0 and s.RequestHandlerClass.timeout == 10.0
    finally:
        s.server_close()


def test_cliente_que_corta_antes_de_la_respuesta_no_escribe_en_stderr(sano, puerto, monkeypatch, capfd):
    real = panel_datos.bandeja
    llego = threading.Event()

    def lenta(*a, **k):
        llego.set()
        time.sleep(0.3)                                  # the client resets the connection meanwhile
        return real(*a, **k)
    monkeypatch.setattr(panel_datos, "bandeja", lenta)
    c = socket.create_connection(("127.0.0.1", puerto), timeout=5)
    c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))   # close → RST
    c.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\n\r\n".encode())
    assert llego.wait(3)
    c.close()
    time.sleep(0.6)
    monkeypatch.setattr(panel_datos, "bandeja", real)
    assert _pedir(puerto)[0] == 200                      # still serving
    assert capfd.readouterr().err == ""


@pytest.mark.parametrize("error,silencio", [(BrokenPipeError, True), (ConnectionResetError, True),
                                            (ValueError, False)])
def test_solo_los_cortes_del_cliente_se_silencian(error, silencio, capfd):
    s = panel_servidor.crear_servidor(0)
    try:
        try:
            raise error("prueba")
        except error:
            s.handle_error(None, ("127.0.0.1", 1))
    finally:
        s.server_close()
    err = capfd.readouterr().err
    assert (err == "") if silencio else (f"{error.__name__}: prueba" in err)


def test_ctrl_c_con_conexiones_inactivas_termina_rapido(entorno):
    """Real `ratifact web --port 0` process: SIGINT with idle connections open ends in < 2 s, code 0, no traceback."""
    Path(entorno["env"]["RATIFACT_CONFIG"]).write_text("{}\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "PYTHONUNBUFFERED": "1"}
    p = subprocess.Popen([sys.executable, "-m", "ratifact", "web", "--port", "0"], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        primera = p.stdout.readline()
        m = re.fullmatch(r"ratifact web: serving the read-only inbox at http://127\.0\.0\.1:(\d+)/ "
                         r"\(Ctrl\+C to stop\)\n", primera)
        assert m, primera
        abiertas = _inactivas(int(m.group(1)), 3)
        abiertas[0].sendall(b"GET / HTTP/1.1\r\n")      # one with an incomplete request
        time.sleep(0.2)
        inicio = time.perf_counter()
        p.send_signal(signal.SIGINT)
        salida, err = p.communicate(timeout=2)
        assert time.perf_counter() - inicio < 2
        assert p.returncode == 0
        assert salida == "\nratifact web: stopped.\n"
        assert err == ""
        for s in abiertas:
            s.close()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
