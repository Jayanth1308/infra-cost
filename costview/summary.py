"""The short written summary at the top of the report.

There are two writers, and the deterministic one always runs:

* `template()` writes the summary from the report with plain string formatting.
  It is what CI, tests and anyone without an API key get.
* `narrate()` asks Claude to write the same summary in plainer language, from a
  small JSON "facts" object built from the report. It is optional (`--ai`).

The model only rewords. Every number in its answer is checked against the facts;
if it states a figure that is not there, the answer is thrown away and the
template is used instead, with the reason logged. A cost summary with an
invented number is worse than a dull one.
"""

from __future__ import annotations

import json
import logging
import os
import re

LOG = logging.getLogger("costview.summary")

MODEL = os.environ.get("COSTVIEW_MODEL", "claude-opus-5-5")

SYSTEM = """You write the monthly infrastructure cost summary for an SRE team and the engineering leads they report to.

You get a JSON object of facts computed from the billing data. Write at most 120 words of plain prose, no headings, no bullet points.

Cover, in this order: the month's total and its change from the previous month; the services that moved the most and by how much; how much cost is unallocated and that it needs owners; the right-sizing candidates, if any.

Rules:
- Use only numbers that appear in the facts. Copy them as given; you may drop the decimals of a currency amount. Do not add, subtract, average or convert anything.
- Call right-sizing savings estimates.
- If a field is null or a list is empty, leave that topic out rather than guessing.
- No advice beyond what the facts contain."""


def facts(report: dict, advice: list[dict], top: int = 6) -> dict:
    """The subset of the report the narrative is allowed to talk about."""
    return {
        "month": report["month"],
        "previous_month": report["previous_month"],
        "currency": report["currency"],
        "total": report["total"],
        "previous_total": report["previous_total"],
        "total_change_pct": report["total_change_pct"],
        "credits": report["credits"],
        "top_services": [{"service": s, "amount": a} for s, a in list(report["by_service"].items())[:top]],
        "movers": [{k: m[k] for k in ("service", "previous", "current", "change", "change_pct")} for m in report["movers"][:top]],
        "unallocated": {
            "total": report["unallocated"]["total"],
            "share_pct": report["unallocated"]["share_pct"],
            "largest": report["unallocated"]["lines"][:3],
        },
        "rightsizing": {
            "down": [{k: a[k] for k in ("resource", "service", "monthly_cost", "estimated_saving")} for a in advice if a["action"] == "down"][:top],
            "up": [{k: a[k] for k in ("resource", "service", "reason")} for a in advice if a["action"] == "up"][:top],
            "estimated_saving_total": round(sum(a["estimated_saving"] for a in advice), 2),
        },
    }


def _money(value: float, currency: str) -> str:
    return f"{currency} {value:,.2f}"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def template(f: dict) -> str:
    cur = f["currency"]
    parts = [f"Infrastructure cost for {f['month']} was {_money(f['total'], cur)}"]
    if f["previous_total"] is not None and f["total_change_pct"] is not None:
        direction = "up" if f["total_change_pct"] >= 0 else "down"
        parts[0] += f", {direction} {abs(f['total_change_pct'])}% from {_money(f['previous_total'], cur)} in {f['previous_month']}"
    parts[0] += "."
    if f["movers"]:
        moves = []
        for m in f["movers"]:
            sign = "+" if m["change"] >= 0 else "-"
            pct = f" ({sign}{abs(m['change_pct'])}%)" if m["change_pct"] is not None else " (new)"
            moves.append(f"{m['service']} {sign}{_money(abs(m['change']), cur)}{pct}")
        parts.append("Largest changes: " + "; ".join(moves) + ".")
    if f["unallocated"]["total"]:
        parts.append(
            f"{_money(f['unallocated']['total'], cur)} ({f['unallocated']['share_pct']}%) is not tied to a service yet and needs a label or an allocation rule."
        )
    down, up = f["rightsizing"]["down"], f["rightsizing"]["up"]
    if down:
        names = ", ".join(a["resource"] for a in down)
        parts.append(
            f"{_count(len(down), 'machine')} {'looks' if len(down) == 1 else 'look'} oversized ({names}), an estimated {_money(f['rightsizing']['estimated_saving_total'], cur)} a month."
        )
    if up:
        parts.append(f"{_count(len(up), 'machine')} {'is' if len(up) == 1 else 'are'} running hot: {', '.join(a['resource'] for a in up)}.")
    return " ".join(parts)


_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def _numbers_in(value) -> list[float]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, str):
        return [float(m.replace(",", "")) for m in _NUMBER.findall(value)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers_in(v)]
    if isinstance(value, list | tuple):
        return [n for v in value for n in _numbers_in(v)] + [float(len(value))]
    return []


def unsupported_numbers(text: str, f: dict) -> list[str]:
    """Numbers in `text` that are not a figure from the facts (allowing rounding to a whole number)."""
    allowed = {abs(n) for n in _numbers_in(f)}
    bad = []
    for token in _NUMBER.findall(text):
        n = abs(float(token.replace(",", "")))
        if not any(abs(n - a) <= 0.5 if n == int(n) else abs(n - a) < 0.005 for a in allowed):
            bad.append(token)
    return bad


def narrate(f: dict, client=None) -> tuple[str, str]:
    """Return (summary, source). source is "claude" or why the template was used."""
    fallback = template(f)
    try:
        import anthropic
    except ImportError:
        return fallback, "template (anthropic package not installed)"

    try:
        client = client or anthropic.Anthropic()
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            # A short rewording task: low effort is enough and keeps the cost per report small.
            output_config={"effort": "low"},
            # If the model declines, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": json.dumps(f, sort_keys=True)}],
        )
    except anthropic.AuthenticationError:
        return fallback, "template (no valid Anthropic credentials)"
    except anthropic.RateLimitError:
        return fallback, "template (rate limited)"
    except anthropic.APIStatusError as exc:
        return fallback, f"template (API error {exc.status_code})"
    except anthropic.APIConnectionError:
        return fallback, "template (could not reach the API)"
    except anthropic.AnthropicError as exc:
        return fallback, f"template ({type(exc).__name__})"
    except TypeError as exc:
        # The SDK raises TypeError when it finds no API key, auth token or profile at all.
        # The message is kept in the source so a genuine bug here is still visible.
        return fallback, f"template ({exc})"

    if response.stop_reason == "refusal":
        return fallback, "template (model declined)"
    if response.stop_reason == "max_tokens":
        return fallback, "template (answer was cut off)"
    text = " ".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        return fallback, "template (empty answer)"
    bad = unsupported_numbers(text, f)
    if bad:
        LOG.warning("discarding AI summary: numbers not in the facts: %s", ", ".join(bad))
        return fallback, f"template (AI summary used figures not in the data: {', '.join(bad)})"
    return text, f"claude ({response.model})"
