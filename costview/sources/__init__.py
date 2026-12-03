"""Billing sources. Each loader returns CostLine objects in the report currency."""

from __future__ import annotations

from pathlib import Path

from costview.model import CostLine, SourceError
from costview.sources import baremetal, digitalocean, gcp

LOADERS = {"gcp": gcp.load, "digitalocean": digitalocean.load, "baremetal": baremetal.load}


def load_all(sources: dict[str, list[Path]], currency: str) -> list[CostLine]:
    lines: list[CostLine] = []
    for kind, paths in sources.items():
        if kind not in LOADERS:
            raise SourceError(f"unknown source type {kind!r}; expected one of {sorted(LOADERS)}")
        for path in paths:
            lines.extend(LOADERS[kind](path, currency))
    return lines
