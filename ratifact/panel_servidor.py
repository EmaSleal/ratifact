"""HTTP server of `ratifact web`: listens only on 127.0.0.1, answers GET and HEAD only, rejects any Host other than
127.0.0.1:<port> or localhost:<port> (against DNS rebinding) and sends no CORS headers. It only reads: each request
builds the inbox again from disk. Each connection gets its own thread and a fixed time limit, so an idle connection
(a browser's speculative one) never blocks the page and Ctrl+C never waits for it."""
from __future__ import annotations

import errno
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

from ratifact import panel_datos, panel_html

DIRECCION = "127.0.0.1"     # fixed on purpose: there is no option to change it
PUERTO_POR_DEFECTO = 8737
TIEMPO_LIMITE = 10.0        # seconds a connection may stay without sending a complete request
_CORTES_DEL_CLIENTE = (BrokenPipeError, ConnectionResetError)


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
        if self.path.split("?", 1)[0] != "/":
            self._responder(404, panel_html.error(404, "Not found."))
            return
        try:
            pagina = panel_html.inicio(panel_datos.bandeja())
        except Exception:      # never a traceback in a response
            self._responder(500, panel_html.error(500, "Internal error while reading the memories."))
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
