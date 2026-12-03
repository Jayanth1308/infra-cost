"""Serve a finished report: the dashboard at /, the data at /api/report.json.

The server reads report.json produced by `costview report`. It never touches a
billing API, so it needs no cloud credentials. Cost data is internal: run it on
localhost or behind an identity-aware proxy, not on a public address.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from costview.render import html


def make_server(report_path: Path, port: int = 8080, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            doc = json.loads(report_path.read_text())  # re-read so a new report shows without a restart
            if self.path == "/api/report.json":
                body, kind, status = json.dumps(doc).encode(), "application/json", 200
            elif self.path == "/healthz":
                body, kind, status = b"ok", "text/plain", 200
            elif self.path in ("/", "/index.html"):
                body, kind, status = html(doc).encode(), "text/html; charset=utf-8", 200
            else:
                body, kind, status = b"not found", "text/plain", 404
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)
