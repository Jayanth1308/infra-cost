"""GCP Cloud Billing export, as newline-delimited JSON.

Produce the file from the standard (or detailed) BigQuery billing export:

    bq query --format=json --nouse_legacy_sql \
      'SELECT invoice.month AS invoice_month, project.id AS project_id,
              service.description AS service, sku.description AS sku,
              resource.name AS resource_name, labels, cost, currency, credits
       FROM `billing.gcp_billing_export_resource_v1_XXXX`
       WHERE invoice.month = "202611"' | jq -c '.[]' > gcp-2026-11.jsonl

Nested and flat column names are both accepted, so a raw export row works too.
Credits (sustained use, committed use, promotions) are negative amounts and are
kept separate from the list cost.
"""

from __future__ import annotations

import json
from pathlib import Path

from costview.model import CostLine, SourceError, check_month


def _get(row: dict, flat: str, nested: tuple[str, str] | None = None, default=None):
    """Read `invoice_month` or `invoice.month`, whichever shape the export used."""
    value = row.get(flat)
    if nested and isinstance(row.get(nested[0]), dict):
        return row[nested[0]].get(nested[1], default)
    return default if value is None else value


def _labels(raw) -> dict[str, str]:
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    return {str(item["key"]): str(item["value"]) for item in raw or []}


def load(path: Path, currency: str) -> list[CostLine]:
    lines: list[CostLine] = []
    for number, text in enumerate(path.read_text().splitlines(), start=1):
        if not text.strip():
            continue
        where = f"{path.name}:{number}"
        row = json.loads(text)
        row_currency = _get(row, "currency", default=currency)
        if row_currency != currency:
            raise SourceError(f"{where}: currency {row_currency}, expected {currency}. Convert before loading; mixed currencies are not summed.")
        invoice = str(_get(row, "invoice_month", ("invoice", "month"), ""))
        if len(invoice) != 6:
            raise SourceError(f"{where}: invoice month missing")
        credits = row.get("credits") or []
        lines.append(
            CostLine(
                provider="gcp",
                month=check_month(f"{invoice[:4]}-{invoice[4:]}", where),
                account=str(_get(row, "project_id", ("project", "id"), "") or "(no project)"),
                resource=str(_get(row, "resource_name", ("resource", "name"), "") or ""),
                sku=f"{_get(row, 'service', ('service', 'description'), '')}: {_get(row, 'sku', ('sku', 'description'), '')}",
                gross=float(row["cost"]),
                credits=sum(float(c["amount"]) for c in credits),
                labels=_labels(row.get("labels")),
            )
        )
    return lines
