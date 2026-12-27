"""HTTP server of `ratifact web`: listens only on 127.0.0.1, answers GET and HEAD only, rejects any Host other than
127.0.0.1:<port> or localhost:<port> (against DNS rebinding) and sends no CORS headers. It only reads: each request
reads the current records from disk and reuses each memory's git history in memory until its HEAD changes. Routes:
"/" (inbox), "/p/<project>" (project page), "/p/<project>/<id>" (record page), "/tasks[?project=<project>]" (open
tasks), "/flow[?days=7|30|90]" (task flow across projects), "/d/<project>" (documents list), "/d/<project>/<path>"
(document page) and "/search?q=…" (cross-project search); anything else, or a segment that does not decode cleanly,
is a 404 that never repeats what was asked. Each connection gets its own thread and a fixed time limit, so an idle
connection never blocks the page and Ctrl+C never waits for it."""
from __future__ import annotations

import errno
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote

from ratifact import (panel_barra, panel_busqueda, panel_datos, panel_docs, panel_ficha, panel_flujo, panel_html,
                      panel_html_flujo, panel_html_resumen, panel_resumen, panel_tareas, registros)

DIRECCION = "127.0.0.1"     # fixed on purpose: there is no option to change it
PUERTO_POR_DEFECTO = 8737
TIEMPO_LIMITE = 10.0        # seconds a connection may stay without sending a complete request
_CORTES_DEL_CLIENTE = (BrokenPipeError, ConnectionResetError)
_ESCAPE_ROTO = re.compile(r"%(?![0-9A-Fa-f]{2})")


def _segmentos(crudos: list[str]) -> tuple[str, ...] | None:
    """Decodes path segments split on "/" before decoding; rejects empty, ".", "..", null bytes, slashes and
    broken escapes or invalid UTF-8."""
    segmentos = []
    for crudo in crudos:
        if not crudo or _ESCAPE_ROTO.search(crudo):
            return None
        try:
            texto = unquote(crudo, errors="strict")
        except UnicodeDecodeError:
            return None
        if texto in (".", "..") or any(c in texto for c in "\x00/\\"):
            return None
        segmentos.append(texto)
    return tuple(segmentos)


def _ruta(path: str) -> tuple[str, ...] | None:
    """() for the inbox, (project,) or (project, id) decoded, or None (404). Rules for /p/ stay strict (2-3 parts)."""
    path = path.split("?", 1)[0].split("#", 1)[0]
    if path == "/":
        return ()
    partes = path.split("/")
    if len(partes) not in (3, 4) or partes[0] or partes[1] != "p":
        return None
    return _segmentos(partes[2:])


def _ruta_docs(path: str) -> tuple[str, ...] | None:
    """(project,) for /d/<project>, (project, relative_path) for /d/<project>/<seg…>, or None."""
    path = path.split("?", 1)[0].split("#", 1)[0]
    partes = path.split("/")
    if len(partes) < 3 or partes[0] or partes[1] != "d":
        return None
    segs = _segmentos(partes[2:])
    if segs is None:
        return None
    return (segs[0],) if len(segs) == 1 else (segs[0], "/".join(segs[1:]))


def _consulta_busqueda(path: str) -> tuple[str | None, str] | None:
    """(q, error) for /search[?…], or None for any other path. Bad query encoding yields an error message, never 500."""
    base, _, qs = path.split("#", 1)[0].partition("?")
    if base != "/search":
        return None
    if not qs:
        return "", ""
    try:
        pares = parse_qsl(qs, keep_blank_values=True, errors="strict")
    except UnicodeDecodeError:
        return None, "The search query is not valid UTF-8."
    for k, v in pares:
        if k == "q":
            return v, ""
    return "", ""


def _consulta_tareas(path: str) -> tuple[str, bool] | None:
    """(project filter, valid) for /tasks[?…], or None for any other path. The first `project` value counts; an empty
    one means all projects; a value that does not decode as UTF-8 is not valid (404)."""
    base, _, qs = path.split("#", 1)[0].partition("?")
    if base != "/tasks":
        return None
    try:
        pares = parse_qsl(qs, keep_blank_values=True, errors="strict")
    except UnicodeDecodeError:
        return "", False
    return next((v for k, v in pares if k == "project"), ""), True


def _consulta_flujo(path: str) -> int | None:
    """7, 30 or 90 for /flow[?days=…], -1 if `days` is invalid (404), or None for any other path."""
    base, _, qs = path.split("#", 1)[0].partition("?")
    if base != "/flow":
        return None
    if not qs:
        return panel_flujo.PERIODO_POR_DEFECTO
    try:
        pares = parse_qsl(qs, keep_blank_values=True, errors="strict")
    except UnicodeDecodeError:
        return -1
    valores = [v for k, v in pares if k == "days"]
    if not valores:
        return panel_flujo.PERIODO_POR_DEFECTO
    if len(valores) == 1 and valores[0] in ("7", "30", "90"):
        return int(valores[0])
    return -1


def _leer_seguro() -> panel_datos.Lectura | None:
    """The request's one read of every project for the sidebar and the page, or None if it fails (the page then
    reads what it needs by itself and the sidebar says it is not available)."""
    try:
        return panel_datos.leer_todo()
    except Exception:
        return None


def _pagina(ruta: tuple[str, ...]) -> str | None:
    """HTML of / and /p/ routes, read now from disk, or None if what it names does not exist."""
    hoy = registros._ahora().date()
    if not ruta:
        lectura = panel_datos.leer_todo()      # one read of the records for the inbox, the summary and the sidebar
        return panel_html.inicio(panel_datos.bandeja(hoy, lectura), panel_resumen.resumen(hoy, lectura),
                                 panel_barra.barra("inbox", lectura, hoy), hoy)
    lectura = _leer_seguro()
    if len(ruta) == 1:
        f = panel_ficha.ficha(ruta[0], lectura)
        return panel_html.ficha(f, panel_barra.barra("proyecto", lectura, hoy, ruta[0])) if f is not None else None
    r = panel_ficha.registro(*ruta, lectura)
    return panel_html.registro(r, panel_barra.barra("dentro", lectura, hoy, ruta[0])) if r is not None else None


def _despachar(path: str) -> str | None:
    """HTML of any supported route, or None (404)."""
    hoy = registros._ahora().date()
    consulta = _consulta_busqueda(path)
    if consulta is not None:
        pagina = panel_busqueda.buscar(*consulta)
        return panel_html.busqueda(pagina, panel_barra.barra("search", _leer_seguro(), hoy))
    tareas = _consulta_tareas(path)
    if tareas is not None:
        lectura = _leer_seguro() if tareas[1] else None
        v = panel_tareas.vista(tareas[0], hoy, lectura) if tareas[1] else None
        return panel_html_resumen.tareas(v, panel_barra.barra("tasks", lectura, hoy)) if v is not None else None
    flujo = _consulta_flujo(path)
    if flujo is not None:
        if flujo < 0:
            return None
        lectura = _leer_seguro()
        v = panel_flujo.vista(flujo, lectura=lectura)
        return panel_html_flujo.flujo(v, panel_barra.barra("flow", lectura, hoy))
    docs = _ruta_docs(path)
    if docs is not None:
        if len(docs) == 1:
            lista = panel_docs.listar(docs[0])
            return panel_html.documentos(lista, _barra_docs(docs[0], hoy)) if lista is not None else None
        doc = panel_docs.documento(docs[0], docs[1])
        return panel_html.documento(doc, _barra_docs(docs[0], hoy)) if doc is not None else None
    ruta = _ruta(path)
    return _pagina(ruta) if ruta is not None else None


def _barra_docs(proyecto: str, hoy) -> str:
    return panel_barra.barra("dentro", _leer_seguro(), hoy, proyecto)


class Manejador(BaseHTTPRequestHandler):
    server_version = "ratifact"
    sys_version = ""
    timeout = TIEMPO_LIMITE     # socket timeout: an incomplete request is dropped and the connection closed

    def log_message(self, formato, *args):     # quiet: no request log on stderr or anywhere else
        pass

    def _host_valido(self) -> bool:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1:
            return False
        puerto = self.server.server_address[1]
        return hosts[0].strip().lower() in {f"{DIRECCION}:{puerto}", f"localhost:{puerto}"}

    def _responder(self, estado: int, html: str, cabeceras: dict | None = None) -> None:
        cuerpo = html.encode("utf-8")
        self.send_response(estado)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Content-Security-Policy", panel_html.CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for k, v in (cabeceras or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _atender(self) -> None:
        if not self._host_valido():
            self._responder(403, panel_html.error(403, "Forbidden."))
            return
        if self.command not in ("GET", "HEAD"):
            self._responder(405, panel_html.error(405, "Method not allowed: this page is read-only."),
                            {"Allow": "GET, HEAD"})
            return
        try:
            pagina = _despachar(self.path)
        except Exception:      # never a traceback in a response
            self._responder(500, panel_html.error(500, "Internal error while reading the memories."))
            return
        if pagina is None:
            self._responder(404, panel_html.error(404, "Not found."))
            return
        self._responder(200, pagina)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _atender


class Servidor(ThreadingHTTPServer):
    daemon_threads = True       # idle connections never keep the process alive
    block_on_close = False      # server_close (Ctrl+C) does not wait for them either

    def handle_error(self, request, client_address):
        """A client that hangs up before the response is normal: nothing on stderr. Any other error keeps the
        standard report on stderr (never in a response)."""
        if isinstance(sys.exc_info()[1], _CORTES_DEL_CLIENTE):
            return
        super().handle_error(request, client_address)


def crear_servidor(puerto: int, tiempo_limite: float = TIEMPO_LIMITE) -> HTTPServer:
    manejador = type("Manejador", (Manejador,), {"timeout": tiempo_limite})
    return Servidor((DIRECCION, puerto), manejador)


def main(puerto: int = PUERTO_POR_DEFECTO) -> int:
    """Runs the server until Ctrl+C. Prints the URL; never opens a browser. Exit code 1 if it cannot listen."""
    try:
        servidor = crear_servidor(puerto)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            print(f"ratifact web: port {puerto} is already in use; choose another one with --port.", file=sys.stderr)
        else:
            print(f"ratifact web: cannot listen on {DIRECCION}:{puerto} ({e.strerror or e}).", file=sys.stderr)
        return 1
    print(f"ratifact web: serving the read-only inbox at http://{DIRECCION}:{servidor.server_address[1]}/ "
          "(Ctrl+C to stop)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nratifact web: stopped.")
    finally:
        servidor.server_close()
    return 0
