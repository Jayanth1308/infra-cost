"""Roll infrastructure cost up by service and environment."""

from __future__ import annotations


def summarize(rows: list[dict]) -> dict:
    by_service: dict[str, float] = {}
    by_environment: dict[str, float] = {}
    total = 0.0
    for row in rows:
        amount = float(row["amount"])
        service = str(row["service"])
        environment = str(row["environment"])
        by_service[service] = by_service.get(service, 0.0) + amount
        by_environment[environment] = by_environment.get(environment, 0.0) + amount
        total += amount
    return {
        "total": round(total, 2),
        "services": dict(sorted(by_service.items())),
        "environments": dict(sorted(by_environment.items())),
    }
