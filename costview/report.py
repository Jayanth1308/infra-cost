"""Turn allocated cost lines into the report: totals, breakdowns, movers and gaps.

The report is plain data (a dict that serialises to JSON). The dashboard, the
Markdown summary and the AI narrative all read from it, so they cannot disagree.
"""

from __future__ import annotations

from collections import defaultdict

from costview.allocate import Config
from costview.model import UNALLOCATED, CostLine


def _r(value: float) -> float:
    return round(value + 0.0, 2)


def _sum_by(lines: list[CostLine], *keys: str) -> dict[str, float]:
    out: dict[str, float] = defaultdict(float)
    for line in lines:
        out[" / ".join(getattr(line, k) for k in keys)] += line.net
    return {k: _r(v) for k, v in sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))}


def _pct(new: float, old: float) -> float | None:
    return None if old == 0 else round((new - old) / old * 100, 1)


def build(lines: list[CostLine], config: Config, month: str | None = None) -> dict:
    months = sorted({line.month for line in lines})
    if not months:
        raise ValueError("no cost lines loaded")
    month = month or months[-1]
    if month not in months:
        raise ValueError(f"no cost lines for {month}; have {months}")
    previous = months[months.index(month) - 1] if months.index(month) > 0 else None

    current = [line for line in lines if line.month == month]
    before = [line for line in lines if line.month == previous] if previous else []

    total = sum(line.net for line in current)
    unallocated = [line for line in current if line.service == UNALLOCATED]
    unallocated_total = sum(line.net for line in unallocated)

    by_service_now = _sum_by(current, "service")
    by_service_before = _sum_by(before, "service")
    changes = []
    for service in sorted(set(by_service_now) | set(by_service_before)):
        new, old = by_service_now.get(service, 0.0), by_service_before.get(service, 0.0)
        changes.append({"service": service, "previous": old, "current": new, "change": _r(new - old), "change_pct": _pct(new, old)})
    changes.sort(key=lambda c: -abs(c["change"]))
    movers = [
        c
        for c in changes
        if previous and abs(c["change"]) >= config.mover_min_amount and (c["change_pct"] is None or abs(c["change_pct"]) >= config.mover_min_pct)
    ]

    gap_lines: dict[tuple[str, str, str], float] = defaultdict(float)
    for line in unallocated:
        gap_lines[(line.provider, line.account, line.resource or line.sku)] += line.net

    return {
        "month": month,
        "previous_month": previous,
        "currency": config.currency,
        "total": _r(total),
        "previous_total": _r(sum(line.net for line in before)) if previous else None,
        "total_change_pct": _pct(total, sum(line.net for line in before)) if previous else None,
        "gross": _r(sum(line.gross for line in current)),
        "credits": _r(sum(line.credits for line in current)),
        "by_provider": _sum_by(current, "provider"),
        "by_service": by_service_now,
        "by_environment": _sum_by(current, "environment"),
        "by_service_environment": _sum_by(current, "service", "environment"),
        "by_component": _sum_by(current, "service", "component"),
        "service_changes": changes,
        "movers": movers,
        "unallocated": {
            "total": _r(unallocated_total),
            "share_pct": round(unallocated_total / total * 100, 1) if total else 0.0,
            "lines": [{"provider": p, "account": a, "item": i, "amount": _r(v)} for (p, a, i), v in sorted(gap_lines.items(), key=lambda kv: -kv[1])],
        },
        "line_count": len(current),
    }
