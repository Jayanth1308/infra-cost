"""Bare-metal servers billed per month (for example Latitude.sh), kept as a small CSV.

    month,provider,server,plan,amount_usd,tags
    2026-11,latitude,val-sol-ash-01,c3.large.x86,1150.00,service=validator;env=prod;component=solana

Bare metal has no billing export worth the name, and the server list changes
rarely, so a reviewed CSV in the repository is the source of truth. Tags use
the same keys as GCP labels.
"""

from __future__ import annotations

import csv
from pathlib import Path

from costview.model import CostLine, SourceError, check_month

REQUIRED = {"month", "provider", "server", "plan", "amount_usd", "tags"}


def _tags(text: str) -> dict[str, str]:
    pairs = [part.split("=", 1) for part in text.split(";") if part.strip()]
    return {key.strip(): value.strip() for key, value in pairs}


def load(path: Path, currency: str) -> list[CostLine]:
    if currency != "USD":
        raise SourceError(f"{path.name}: amounts are amount_usd, the report currency is {currency}")
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise SourceError(f"{path.name}: missing columns {sorted(missing)}")
        return [
            CostLine(
                provider="baremetal",
                month=check_month(row["month"], f"{path.name}:{number}"),
                account=row["provider"],
                resource=row["server"],
                sku=row["plan"],
                gross=float(row["amount_usd"]),
                labels=_tags(row["tags"]),
            )
            for number, row in enumerate(reader, start=2)
        ]
