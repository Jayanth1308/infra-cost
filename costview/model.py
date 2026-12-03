"""The one shape every provider is normalised into."""

from __future__ import annotations

from dataclasses import dataclass, field

DIMENSIONS = ("service", "environment", "component")
UNALLOCATED = "unallocated"


class SourceError(ValueError):
    """A billing file that cannot be read safely (wrong currency, missing column, bad month)."""


@dataclass
class CostLine:
    provider: str  # gcp | digitalocean | baremetal
    month: str  # YYYY-MM
    account: str  # GCP project, DO project, bare-metal provider
    resource: str  # instance / droplet / server name, or "" when the provider does not give one
    sku: str  # what was bought: "N2 Instance Core", "Droplet", "c3.large.x86"
    gross: float  # list cost before credits
    credits: float = 0.0  # zero or negative
    labels: dict[str, str] = field(default_factory=dict)
    # Filled in by allocate():
    service: str = UNALLOCATED
    environment: str = UNALLOCATED
    component: str = UNALLOCATED
    allocated_by: str = ""

    @property
    def net(self) -> float:
        return self.gross + self.credits


def check_month(value: str, where: str) -> str:
    parts = value.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or not all(p.isdigit() for p in parts) or not 1 <= int(parts[1]) <= 12:
        raise SourceError(f"{where}: month {value!r} is not YYYY-MM")
    return value
