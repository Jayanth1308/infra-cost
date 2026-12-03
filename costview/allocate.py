"""Give every cost line a service, environment and component.

Order, per dimension:

1. a label (GCP labels, bare-metal tags), using the label keys in allocation.yaml;
2. the first rule whose `match` fits and that sets the dimension;
3. otherwise the line stays `unallocated`, and the report lists it so someone tags it.

A rule never overwrites a label. `match` values are regular expressions searched
in the line's provider, account, resource and sku. A cost that cannot be traced
to a service is shown as unallocated, never spread across services by guesswork.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from costview.model import DIMENSIONS, UNALLOCATED, CostLine

MATCH_FIELDS = ("provider", "account", "resource", "sku")


class ConfigError(ValueError):
    pass


@dataclass
class Rule:
    name: str
    match: dict[str, re.Pattern]
    set: dict[str, str]

    def fits(self, line: CostLine) -> bool:
        return all(pattern.search(getattr(line, key)) for key, pattern in self.match.items())


@dataclass
class Config:
    currency: str
    label_keys: dict[str, str]
    rules: list[Rule]
    mover_min_amount: float
    mover_min_pct: float


def load_config(path: Path) -> Config:
    raw = yaml.safe_load(path.read_text()) or {}
    label_keys = raw.get("labels") or {}
    unknown = set(label_keys) - set(DIMENSIONS)
    if unknown:
        raise ConfigError(f"labels: unknown dimensions {sorted(unknown)}")
    rules = []
    for index, item in enumerate(raw.get("rules") or []):
        name = item.get("name") or f"rule {index + 1}"
        match = item.get("match") or {}
        sets = item.get("set") or {}
        if not match or not sets:
            raise ConfigError(f"{name}: a rule needs both match and set")
        if set(match) - set(MATCH_FIELDS):
            raise ConfigError(f"{name}: match keys must be in {MATCH_FIELDS}")
        if set(sets) - set(DIMENSIONS):
            raise ConfigError(f"{name}: set keys must be in {DIMENSIONS}")
        try:
            compiled = {key: re.compile(str(value)) for key, value in match.items()}
        except re.error as exc:
            raise ConfigError(f"{name}: bad pattern: {exc}") from exc
        rules.append(Rule(name, compiled, {k: str(v) for k, v in sets.items()}))
    movers = raw.get("movers") or {}
    return Config(
        currency=str(raw.get("currency", "USD")),
        label_keys={k: str(v) for k, v in label_keys.items()},
        rules=rules,
        mover_min_amount=float(movers.get("min_amount", 50)),
        mover_min_pct=float(movers.get("min_pct", 10)),
    )


def allocate(lines: list[CostLine], config: Config) -> list[CostLine]:
    for line in lines:
        how = []
        for dimension in DIMENSIONS:
            key = config.label_keys.get(dimension)
            if key and line.labels.get(key):
                setattr(line, dimension, line.labels[key])
                how.append(f"{dimension}=label")
        for rule in config.rules:
            todo = {d: v for d, v in rule.set.items() if getattr(line, d) == UNALLOCATED}
            if todo and rule.fits(line):
                for dimension, value in todo.items():
                    setattr(line, dimension, value)
                how.append(f"{'+'.join(todo)}={rule.name}")
        line.allocated_by = ", ".join(how)
    return lines
