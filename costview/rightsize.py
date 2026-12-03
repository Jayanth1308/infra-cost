"""Right-sizing candidates from utilisation, joined to cost.

Input is a CSV exported from Prometheus (node_exporter) for the same month:

    resource,vcpus,memory_gb,cpu_p95,mem_p95,days_observed
    rpc-arb-fra1-02,8,16,0.18,0.31,30

cpu_p95 / mem_p95 are fractions (0.18 = 18%) of the machine. The query used is
in docs/utilisation.md.

The rules are deliberately conservative:

* fewer than `min_days` of data → not judged (listed as "not enough data");
* both p95 values under the "down" thresholds → candidate to go one size down;
  the saving shown is an estimate (half the monthly cost, the usual step between
  machine sizes) and is labelled as one;
* either p95 over the "up" thresholds → at risk, look at it before it pages;
* anything else → left alone.

Blockchain nodes often idle on CPU and spike on sync or reorg, so memory and the
p95 (not the average) decide, and nothing here resizes anything.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

from costview.model import CostLine

DOWN_CPU, DOWN_MEM = 0.35, 0.45
UP_CPU, UP_MEM = 0.85, 0.90
MIN_DAYS = 14


@dataclass
class Advice:
    resource: str
    service: str
    environment: str
    monthly_cost: float
    cpu_p95: float
    mem_p95: float
    action: str  # down | up | none | not enough data
    estimated_saving: float
    reason: str


def load_utilisation(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def advise(utilisation: list[dict], lines: list[CostLine], month: str, min_days: int = MIN_DAYS) -> list[Advice]:
    cost: dict[str, float] = {}
    owner: dict[str, tuple[str, str]] = {}
    for line in lines:
        if line.month == month and line.resource:
            cost[line.resource] = cost.get(line.resource, 0.0) + line.net
            owner[line.resource] = (line.service, line.environment)

    out = []
    for row in utilisation:
        name = row["resource"]
        if name not in cost:
            continue  # utilisation for something not billed this month: nothing to save
        cpu, mem, days = float(row["cpu_p95"]), float(row["mem_p95"]), int(row["days_observed"])
        monthly = round(cost[name], 2)
        service, environment = owner[name]
        if days < min_days:
            action, saving, reason = "not enough data", 0.0, f"{days} days observed, need {min_days}"
        elif cpu >= UP_CPU or mem >= UP_MEM:
            action, saving, reason = "up", 0.0, f"p95 CPU {cpu:.0%}, memory {mem:.0%}: little headroom for a sync or reorg spike"
        elif cpu < DOWN_CPU and mem < DOWN_MEM:
            action, saving, reason = "down", round(monthly / 2, 2), f"p95 CPU {cpu:.0%}, memory {mem:.0%} over {days} days"
        else:
            action, saving, reason = "none", 0.0, f"p95 CPU {cpu:.0%}, memory {mem:.0%}"
        out.append(Advice(name, service, environment, monthly, cpu, mem, action, saving, reason))
    order = {"up": 0, "down": 1, "not enough data": 2, "none": 3}
    return sorted(out, key=lambda a: (order[a.action], -a.monthly_cost))


def as_dicts(advice: list[Advice]) -> list[dict]:
    return [asdict(a) for a in advice]
