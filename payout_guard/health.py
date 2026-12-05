"""Tiny web page so a host that expects a web service (and an uptime pinger) can see the bot is alive."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class _Handler(BaseHTTPRequestHandler):
    def _ok(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()

    def do_GET(self):
        self._ok()
        self.wfile.write(b"Payout Watch is running")

    def do_HEAD(self):
        self._ok()

    def log_message(self, *args):
        pass


def start(port):
    server = HTTPServer(("0.0.0.0", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
