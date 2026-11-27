#!/usr/bin/env python3
"""Serve infrastructure cost grouped by service and environment."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from aggregate import summarize

ROWS = json.loads(Path(__file__).with_name("costs.json").read_text())
REPORT = summarize(ROWS)


def page() -> bytes:
    service_rows = "".join(
        f"<tr><td>{name}</td><td>{amount:.2f}</td></tr>"
        for name, amount in REPORT["services"].items()
    )
    env_rows = "".join(
        f"<tr><td>{name}</td><td>{amount:.2f}</td></tr>"
        for name, amount in REPORT["environments"].items()
    )
    html = f"""<!doctype html>
<meta charset="utf-8">
<title>Infrastructure cost</title>
<style>
  body {{ font: 16px/1.5 ui-sans-serif, sans-serif; background:#04060d; color:#eef6fc; margin:2rem; }}
  h1 {{ font-weight: 600; }}
  table {{ border-collapse: collapse; margin: 1rem 0 2rem; }}
  td, th {{ border-bottom: 1px solid #1a2840; padding: 0.4rem 1.2rem 0.4rem 0; text-align: left; }}
  .total {{ color: #5ae6c0; }}
</style>
<h1>Infrastructure cost</h1>
<p class="total">Total {REPORT["total"]:.2f}</p>
<h2>By service</h2>
<table><tr><th>Service</th><th>Amount</th></tr>{service_rows}</table>
<h2>By environment</h2>
<table><tr><th>Environment</th><th>Amount</th></tr>{env_rows}</table>
"""
    return html.encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/cost":
            body, content_type = json.dumps(REPORT).encode(), "application/json"
        else:
            body, content_type = page(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
