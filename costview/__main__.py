"""Command line.

python -m costview report --config allocation.yaml \
    --gcp sample/gcp-billing.jsonl --digitalocean sample/do-invoice-2026-10.csv --digitalocean sample/do-invoice-2026-11.csv \
    --baremetal sample/baremetal.csv --utilisation sample/utilisation-2026-11.csv \
    --out report.json --markdown report.md [--ai] [--month 2026-11] [--max-unallocated-pct 5]

python -m costview serve --report report.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from costview import render, report, rightsize, summary
from costview.allocate import allocate, load_config
from costview.model import SourceError
from costview.sources import load_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="costview")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("report", help="build the monthly report")
    r.add_argument("--config", type=Path, default=Path("allocation.yaml"))
    r.add_argument("--gcp", type=Path, action="append", default=[], help="billing export as JSON lines (repeatable)")
    r.add_argument("--digitalocean", type=Path, action="append", default=[], help="invoice items CSV (repeatable)")
    r.add_argument("--baremetal", type=Path, action="append", default=[], help="bare-metal CSV (repeatable)")
    r.add_argument("--utilisation", type=Path, help="Prometheus utilisation CSV for right-sizing")
    r.add_argument("--month", help="YYYY-MM; default is the latest month in the data")
    r.add_argument("--out", type=Path, default=Path("report.json"))
    r.add_argument("--markdown", type=Path, help="also write the Markdown report here")
    r.add_argument("--ai", action="store_true", help="ask Claude to word the summary (falls back to the template)")
    r.add_argument("--max-unallocated-pct", type=float, help="exit 1 if more than this share of cost has no service")

    s = sub.add_parser("serve", help="dashboard for a report.json")
    s.add_argument("--report", type=Path, default=Path("report.json"))
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.command == "serve":
        from costview.web import make_server

        server = make_server(args.report, args.port, args.host)
        logging.info("serving on http://%s:%d", args.host, args.port)
        server.serve_forever()
        return 0

    config = load_config(args.config)
    try:
        lines = load_all({"gcp": args.gcp, "digitalocean": args.digitalocean, "baremetal": args.baremetal}, config.currency)
        built = report.build(allocate(lines, config), config, args.month)
    except (SourceError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    advice = rightsize.as_dicts(rightsize.advise(rightsize.load_utilisation(args.utilisation), lines, built["month"])) if args.utilisation else []
    f = summary.facts(built, advice)
    text, source = summary.narrate(f) if args.ai else (summary.template(f), "template")
    doc = {"report": built, "rightsizing": advice, "summary": {"text": text, "source": source}}

    args.out.write_text(json.dumps(doc, indent=2))
    md = render.markdown(doc)
    if args.markdown:
        args.markdown.write_text(md)
    print(md)

    if args.max_unallocated_pct is not None and built["unallocated"]["share_pct"] > args.max_unallocated_pct:
        print(f"unallocated cost is {built['unallocated']['share_pct']}%, limit {args.max_unallocated_pct}%", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
