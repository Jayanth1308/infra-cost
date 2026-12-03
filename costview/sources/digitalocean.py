"""DigitalOcean invoice items, as the CSV the billing page downloads.

Columns used: product, description, start, USD, project_name. The droplet or
cluster name is the text before the first " (" in `description`. DigitalOcean
does not carry tags into the invoice, so these lines are allocated by name rules.
"""

from __future__ import annotations

import csv
from pathlib import Path

from costview.model import CostLine, SourceError, check_month

REQUIRED = {"product", "description", "start", "USD", "project_name"}


def load(path: Path, currency: str) -> list[CostLine]:
    if currency != "USD":
        raise SourceError(f"{path.name}: DigitalOcean invoices are in USD, the report currency is {currency}")
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise SourceError(f"{path.name}: missing columns {sorted(missing)}")
        lines = []
        for number, row in enumerate(reader, start=2):
            where = f"{path.name}:{number}"
            amount = float(row["USD"].replace("$", "").replace(",", ""))
            lines.append(
                CostLine(
                    provider="digitalocean",
                    month=check_month(row["start"][:7], where),
                    account=row["project_name"] or "(no project)",
                    resource=row["description"].split(" (", 1)[0].strip(),
                    sku=row["product"],
                    gross=amount if amount > 0 else 0.0,
                    credits=amount if amount < 0 else 0.0,
                )
            )
    return lines
