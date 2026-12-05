"""Local-only HTTP server fixture for integration tests and benchmarks."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import unquote, urlsplit


@contextmanager
def serve(respond):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path.split("/")
            if len(path) != 4 or path[1] != "inventory":
                self.send_error(404)
                return
            status, body, headers = respond(tuple(unquote(x) for x in path[2:]))
            self.send_response(status)
            fields = tuple(headers.items()) if isinstance(headers, dict) else tuple(headers)
            for name, value in fields:
                self.send_header(name, str(value))
            if not any(name.lower() == 'content-length' for name, _ in fields):
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                        daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=3)
