"""Markdown and HTML views of a finished report. Both read the same JSON."""

from __future__ import annotations

from html import escape


def _m(value: float | None, currency: str) -> str:
    return "–" if value is None else f"{currency} {value:,.2f}"


def _pct(value: float | None) -> str:
    return "new" if value is None else f"{value:+.1f}%"


def markdown(doc: dict) -> str:
    r, cur = doc["report"], doc["report"]["currency"]
    out = [f"# Infrastructure cost, {r['month']}", "", doc["summary"]["text"], "", f"_Summary: {doc['summary']['source']}_", ""]
    out += ["| | |", "|---|---|", f"| Total (net) | {_m(r['total'], cur)} |", f"| Credits | {_m(r['credits'], cur)} |"]
    if r["previous_month"]:
        out.append(f"| {r['previous_month']} | {_m(r['previous_total'], cur)} ({_pct(r['total_change_pct'])}) |")
    out.append(f"| Unallocated | {_m(r['unallocated']['total'], cur)} ({r['unallocated']['share_pct']}%) |")
    out += ["", "## By service", "", "| Service | Amount | Change |", "|---|--:|--:|"]
    changes = {c["service"]: c for c in r["service_changes"]}
    for service, amount in r["by_service"].items():
        c = changes.get(service)
        delta = f"{_m(c['change'], cur)} ({_pct(c['change_pct'])})" if c and r["previous_month"] else ""
        out.append(f"| {service} | {_m(amount, cur)} | {delta} |")
    out += ["", "## By service and environment", "", "| Service / environment | Amount |", "|---|--:|"]
    out += [f"| {k} | {_m(v, cur)} |" for k, v in r["by_service_environment"].items()]
    out += ["", "## By provider", "", "| Provider | Amount |", "|---|--:|"]
    out += [f"| {k} | {_m(v, cur)} |" for k, v in r["by_provider"].items()]
    if r["unallocated"]["lines"]:
        out += ["", "## Needs an owner", "", "| Provider | Account | Item | Amount |", "|---|---|---|--:|"]
        out += [f"| {g['provider']} | {g['account']} | {g['item']} | {_m(g['amount'], cur)} |" for g in r["unallocated"]["lines"]]
    advice = [a for a in doc["rightsizing"] if a["action"] != "none"]
    if advice:
        out += ["", "## Right-sizing", "", "| Resource | Service | Monthly | Action | Est. saving | Why |", "|---|---|--:|---|--:|---|"]
        out += [
            f"| {a['resource']} | {a['service']} | {_m(a['monthly_cost'], cur)} | {a['action']} | "
            f"{_m(a['estimated_saving'], cur) if a['estimated_saving'] else ''} | {a['reason']} |"
            for a in advice
        ]
        out += ["", "Savings are estimates (one machine size down is roughly half the price). Nothing is resized automatically."]
    return "\n".join(out) + "\n"


def _bars(items: dict[str, float], currency: str) -> str:
    top = max(items.values(), default=0) or 1
    rows = "".join(
        f'<tr><th scope="row">{escape(k)}</th><td class="num">{_m(v, currency)}</td>'
        f'<td class="bar"><span style="width:{max(v, 0) / top * 100:.1f}%"></span></td></tr>'
        for k, v in items.items()
    )
    return f"<table>{rows}</table>"


def html(doc: dict) -> str:
    r, cur = doc["report"], doc["report"]["currency"]
    changes = "".join(
        f'<tr><th scope="row">{escape(c["service"])}</th><td class="num">{_m(c["previous"], cur)}</td><td class="num">{_m(c["current"], cur)}</td>'
        f'<td class="num {"up" if c["change"] > 0 else "down"}">{_m(c["change"], cur)} ({_pct(c["change_pct"])})</td></tr>'
        for c in r["service_changes"]
    )
    gaps = "".join(
        f"<tr><td>{escape(g['provider'])}</td><td>{escape(g['account'])}</td><td>{escape(g['item'])}</td><td class=num>{_m(g['amount'], cur)}</td></tr>"
        for g in r["unallocated"]["lines"]
    )
    advice = "".join(
        f"<tr><td>{escape(a['resource'])}</td><td>{escape(a['service'])}</td><td class=num>{_m(a['monthly_cost'], cur)}</td>"
        f"<td><span class='tag {escape(a['action'].replace(' ', '-'))}'>{escape(a['action'])}</span></td>"
        f"<td class=num>{_m(a['estimated_saving'], cur) if a['estimated_saving'] else ''}</td><td>{escape(a['reason'])}</td></tr>"
        for a in doc["rightsizing"]
    )
    prev = (
        f"<div><b>{_m(r['previous_total'], cur)}</b><span>{escape(r['previous_month'])} ({_pct(r['total_change_pct'])})</span></div>"
        if r["previous_month"]
        else ""
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Infrastructure cost · {escape(r["month"])}</title>
<style>
:root {{ color-scheme: light dark; --fg:#0f172a; --muted:#64748b; --line:#e2e8f0; --bar:#0ea5e9; --bg:#fff; }}
@media (prefers-color-scheme: dark) {{ :root {{ --fg:#e2e8f0; --muted:#94a3b8; --line:#1e293b; --bar:#38bdf8; --bg:#0b1120; }} }}
body {{ font:15px/1.5 system-ui,sans-serif; color:var(--fg); background:var(--bg); max-width:1100px; margin:2rem auto; padding:0 1rem; }}
h1 {{ margin:0 0 .25rem }} h2 {{ margin-top:2.2rem; font-size:1.1rem }}
.summary {{ border-left:3px solid var(--bar); padding:.25rem 1rem; }} .source {{ color:var(--muted); font-size:.85rem }}
.kpis {{ display:flex; gap:2rem; flex-wrap:wrap; margin:1.5rem 0 }} .kpis div {{ display:flex; flex-direction:column }} .kpis b {{ font-size:1.4rem }} .kpis span {{ color:var(--muted) }}
table {{ border-collapse:collapse; width:100% }} th,td {{ text-align:left; padding:.35rem .6rem; border-bottom:1px solid var(--line); vertical-align:top }}
th[scope=row] {{ font-weight:500; white-space:nowrap }} .num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap }}
.bar {{ width:45% }} .bar span {{ display:block; height:.7rem; background:var(--bar); border-radius:2px }}
.up {{ color:#dc2626 }} .down {{ color:#16a34a }}
.tag {{ font-size:.8rem; padding:.05rem .45rem; border-radius:999px; border:1px solid var(--line) }} .tag.up {{ border-color:#dc2626 }} .tag.down {{ border-color:#16a34a }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:2rem }}
</style>
<h1>Infrastructure cost, {escape(r["month"])}</h1>
<p class="source">{r["line_count"]} billing lines · GCP, DigitalOcean and bare metal in {escape(cur)} · <a href="/api/report.json">JSON</a></p>
<p class="summary">{escape(doc["summary"]["text"])}</p><p class="source">Summary: {escape(doc["summary"]["source"])}</p>
<div class="kpis"><div><b>{_m(r["total"], cur)}</b><span>net this month</span></div>{prev}
<div><b>{_m(r["credits"], cur)}</b><span>credits</span></div>
<div><b>{_m(r["unallocated"]["total"], cur)}</b><span>unallocated ({r["unallocated"]["share_pct"]}%)</span></div></div>
<div class="grid"><section><h2>By service</h2>{_bars(r["by_service"], cur)}</section>
<section><h2>By environment</h2>{_bars(r["by_environment"], cur)}<h2>By provider</h2>{_bars(r["by_provider"], cur)}</section></div>
<h2>Month over month</h2><table><tr><th>Service</th><th class=num>{escape(r["previous_month"] or "previous")}</th><th class=num>{escape(r["month"])}</th><th class=num>Change</th></tr>{changes}</table>
<h2>By service and component</h2>{_bars(r["by_component"], cur)}
<h2>Needs an owner</h2>{"<table><tr><th>Provider</th><th>Account</th><th>Item</th><th class=num>Amount</th></tr>" + gaps + "</table>" if gaps else "<p>Every line is allocated.</p>"}
<h2>Right-sizing</h2>{"<table><tr><th>Resource</th><th>Service</th><th class=num>Monthly</th><th>Action</th><th class=num>Est. saving</th><th>Why</th></tr>" + advice + "</table><p class=source>Savings are estimates. Nothing is resized automatically.</p>" if advice else "<p>No utilisation data loaded.</p>"}
</html>
"""
