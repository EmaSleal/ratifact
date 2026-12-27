"""`ratifact web`: read-only local inbox across every registered project (proposed decisions, tasks in review and
waiting items past their review date), served only on 127.0.0.1."""
from __future__ import annotations

import datetime as dt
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

from ratifact import (cli, panel_barra, panel_busqueda, panel_datos, panel_docs, panel_estilos, panel_ficha,
                      panel_flujo, panel_historial, panel_html, panel_html_base, panel_html_flujo, panel_html_inicio,
                      panel_html_resumen, panel_resumen, panel_servidor, panel_tareas, recorrido)
from ratifact.panel_datos import Fila
from web_comun import (AVISOS_ESPERADOS, CSP, _agregar_proyecto, _commit, _foto, _inactivas, _memoria_v2,  # noqa: F401
                       _pedir, _registro, con_problemas, hoy, puerto, sano)


# ───────────────────────── data ─────────────────────────

def test_bandeja_tres_grupos_solo_estados_que_esperan(sano, hoy):
    b = panel_datos.bandeja(hoy)
    assert b.decisiones == [Fila("sano", "ADR-001", "Decisión propuesta", "2026-12-01")]
    assert b.tareas == [Fila("sano", "T-001", "Tarea en revisión", "no data")]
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
    assert b.tareas == [Fila("sano", "T-001", "Tarea en revisión", "no data")]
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

def test_pagina_muestra_grupos_totales_y_filas(sano, puerto):
    estado, cab, cuerpo = _pedir(puerto)
    assert estado == 200
    assert cab["content-type"] == ["text/html; charset=utf-8"]
    assert cab["content-security-policy"] == [CSP]
    assert "<h2>Proposed decisions (1)</h2>" in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td class="id"><a href="/p/sano/ADR-001">ADR-001</a></td>'
            '<td>Decisión propuesta</td><td class="fecha">2026-12-01</td></tr>') in cuerpo
    assert "<h2>Tasks in review (1)</h2>" in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td class="id"><a href="/p/sano/T-001">T-001</a></td>'
            '<td>Tarea en revisión</td><td class="fecha">no data</td></tr>') in cuerpo
    assert "<th>Waiting since</th>" in cuerpo
    assert "<h2>Waiting items past their review date (1)</h2>" in cuerpo
    assert "<th>Review</th>" in cuerpo
    assert ('<tr><td><a href="/p/sano">sano</a></td><td class="id"><a href="/p/sano/P-001">P-001</a></td>'
            '<td>Espera vencida</td><td class="fecha">2026-12-18 &middot; '
            '<span class="vencido">1 day overdue</span></td></tr>') in cuerpo
    grupos = cuerpo.split("<h2>Next actions")[0]          # the three inbox groups, before the new sections
    for oculto in ("ADR-002", "T-002", "P-002", "P-003", "P-004"):
        assert oculto not in grupos
    assert "P-003" in cuerpo.split("<h2>Next actions")[1]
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
    assert '<td class="id"><a href="/p/sano/T-002">T-002</a></td><td>Ahora en revisión</td>' in cuerpo


def test_pagina_con_proyectos_con_problemas(con_problemas, puerto):
    estado, _, cuerpo = _pedir(puerto)
    assert estado == 200
    assert "<h2>Projects not read (5)</h2>" in cuerpo
    for a in AVISOS_ESPERADOS:
        assert (f"<li><strong><a href=\"/p/{a.proyecto}\">{a.proyecto}</a></strong>: "
                f"{panel_html._e(a.motivo)}</li>") in cuerpo
    assert "2 of 7 projects read." in cuerpo
    assert "<h2>Proposed decisions (2)</h2>" in cuerpo
    assert ('<td><a href="/p/sin_codigo">sin_codigo</a></td>'
            '<td class="id"><a href="/p/sin_codigo/ADR-007">ADR-007</a></td>') in cuerpo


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
    assert '<td><a href="/p/%3Cb%3Eraro%3C%2Fb%3E">&lt;b&gt;raro&lt;/b&gt;</a></td>' in cuerpo
    assert "<script" not in cuerpo and "<b>" not in cuerpo


@pytest.mark.parametrize("ruta", ["/", "/tasks", "/tasks?project=sano", "/flow", "/flow?days=7"])
def test_pagina_sin_javascript_ni_recursos_de_red(sano, puerto, ruta):
    cuerpo = _pedir(puerto, ruta=ruta)[2]
    assert not re.search(
        r"<script|<link|<img|<iframe|\bsrc=|\bhref=(?!\"(?:/(?!/)|#[a-z0-9-]+\"))|https?://|@import|url\(|\bon\w+=",
        cuerpo)


# ───────────────────────── read-only ─────────────────────────

def test_ninguna_ruta_escribe_nada(con_problemas, entorno, monkeypatch):
    """Every file of every memory (with .git), projects.json and settings.json is identical byte for byte after all
    routes (inbox with its git history read, project pages, record pages, 404s), and no file appears (.lock,
    telemetry, running-server record), v1 memory included."""
    monkeypatch.setenv("XDG_STATE_HOME", str(entorno["tmp"] / "state"))
    _commit(entorno["base"] / ".ratifact" / "sano", "2026-12-10T12:00:00+00:00")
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
        assert '<td class="fecha">2026-12-10 · 9 days</td>' in _pedir(p)[2]        # the history was read
        rutas = ["/p/sano", "/p/sano/T-001", "/p/sano/ADR-001", "/p/ilegible", "/p/ilegible/ADR-001",
                 "/p/ilegible/ADR-002", "/p/viejo", "/p/viejo/T-001", "/p/falta", "/p/futuro/ADR-001", "/p/nadie",
                 "/p/sano/T-999", "/p/sano/%2e%2e%2fschema.json"]
        nuevas = [_pedir(p, m, ruta=r)[0] for r in rutas for m in ("GET", "HEAD", "POST")]
        tareas = [_pedir(p, m, ruta=r)[0] for r in ("/tasks", "/tasks?project=sano", "/tasks?project=",
                                                    "/tasks?project=viejo", "/tasks?project=nadie")
                  for m in ("GET", "HEAD", "POST")]
    finally:
        s.shutdown()
        s.server_close()
    assert estados == [200, 200, 405, 405, 405, 405, 405, 404, 403, 403]
    assert nuevas == [200, 200, 405] * 10 + [404, 404, 405] * 3
    assert tareas == [200, 200, 405] * 4 + [404, 404, 405]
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

@pytest.mark.parametrize("modulo", [panel_datos, panel_ficha, panel_docs, panel_busqueda, panel_html,
                                    panel_servidor, recorrido, panel_html_base, panel_html_inicio, panel_estilos,
                                    panel_barra, panel_html_resumen, panel_resumen, panel_tareas, panel_flujo,
                                    panel_html_flujo, panel_historial])
def test_modulos_nuevos_no_superan_300_lineas(modulo):
    assert len(Path(modulo.__file__).read_text(encoding="utf-8").splitlines()) <= 300


@pytest.mark.parametrize("archivo,tope", [("test_web.py", 499), ("web_comun.py", 300), ("test_web_ficha.py", 300),
                                          ("test_web_espera.py", 300), ("test_web_seguridad.py", 300),
                                          ("test_web_docs.py", 300), ("test_web_busqueda.py", 300),
                                          ("test_web_docs_seguridad.py", 300),
                                          ("test_web_resumen.py", 300), ("test_web_tareas.py", 300), ("test_web_barra.py", 300),
                                          ("test_web_tema.py", 300), ("test_web_diseno.py", 300),
                                          ("test_web_flujo.py", 499), ("test_web_flujo_errores.py", 499),
                                          ("test_web_flujo_resumen.py", 499), ("test_web_historial.py", 499),
                                          ("test_informe_flujo_danado.py", 499)])
def test_archivos_de_prueba_del_panel_acotados(archivo, tope):
    assert len((Path(__file__).parent / archivo).read_text(encoding="utf-8").splitlines()) <= tope


def test_panel_no_importa_herramientas():
    import ast
    raiz = Path(panel_servidor.__file__).parent
    for archivo in sorted([*raiz.glob("panel_*.py"), raiz / "recorrido.py"]):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                for a in nodo.names:
                    assert not a.name.startswith(("ratifact.herramientas", "ratifact.app")), (archivo.name, a.name)
            elif isinstance(nodo, ast.ImportFrom) and nodo.module:
                assert not nodo.module.startswith(("ratifact.herramientas", "ratifact.app")), (archivo.name, nodo.module)


# ───────────────────────── idle connections, time limit, hang-ups, Ctrl+C ─────────────────────────

@pytest.mark.parametrize("ruta,marca", [("/", "<h2>Proposed decisions (1)</h2>"), ("/tasks", "<h2>todo (0)</h2>"),
                                        ("/tasks?project=sano", "<h2>in_review (1)</h2>")])
@pytest.mark.parametrize("n", [1, 4])
def test_conexiones_inactivas_no_bloquean_la_pagina(sano, puerto, n, ruta, marca):
    abiertas = _inactivas(puerto, n)
    try:
        inicio = time.perf_counter()
        estado, _, cuerpo = _pedir(puerto, ruta=ruta, timeout=1)
        assert time.perf_counter() - inicio < 1
        assert estado == 200 and marca in cuerpo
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
