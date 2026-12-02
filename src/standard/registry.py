"""Table registry and standard loaders (blueprint 6.2, 8.7)."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field

from ..settings import ROOT


@dataclass
class Entry:
    layer: str
    schema: str
    table: str
    kind: str
    owner_role: str = ""
    steward: str = ""
    grain: str = ""
    description: str = ""
    contains_pii: bool = False
    pii_columns: list = field(default_factory=list)
    certification: str = "n/a"
    caveats: str = ""
    freshness_sla_hours: int | None = None
    consumers: list = field(default_factory=list)
    retention_days: int = 0
    disposition: str = ""
    contract_version: int = 1
    adr_ref: str = ""
    how_to_use: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.layer, self.schema, self.table)


def load_registry(path=None) -> list[Entry]:
    d = tomllib.loads((path or ROOT / "config" / "registry" / "table_registry.toml").read_text())
    return [Entry(**t) for t in d["table"]]


def load_standard(path=None) -> dict:
    return tomllib.loads((path or ROOT / "config" / "standard.toml").read_text())
