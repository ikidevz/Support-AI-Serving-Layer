"""Settings and the ONE place that builds every catalog, schema and table name (blueprint section 16)."""
from __future__ import annotations

import hashlib
import os
import random
import tomllib
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]      # repository root (src/ sits directly under it)

LAKE_LAYERS = ("bronze", "silver", "gold")
ALL_LAYERS = ("bronze", "silver", "gold", "platinum")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAI_", extra="ignore")

    environment: Literal["dev", "test", "prod"] = "dev"      # becomes part of catalog and database names
    scale_profile: Literal["dev", "demo", "stress"] = "dev"
    seed: int = 20260302
    start_date: date = date(2026, 3, 2)
    days_to_simulate: int = 3
    run_date: str = "auto"
    extraction_overlap_minutes: int = 15
    grace_runs: int = 2

    lake_backend: str = "duckdb"
    minilake_host: str = "http://localhost:8000"
    minilake_token: str = "dev"
    workdir: str = "."

    embedding_backend: str = "fastembed"
    embedding_model_id: str = "BAAI/bge-small-en-v1.5"
    embedding_model_revision: str = "unpinned-pending-spike-S1"
    embedding_dim: int = 384
    embedding_batch_size: int = 64

    chunk_size_tokens: int = 200
    chunk_overlap_tokens: int = 40
    min_chunk_tokens: int = 20
    max_chunk_tokens: int = 320
    chunker_version: str = "c1"

    vector_candidates: int = 50
    text_candidates: int = 50
    rrf_k: int = 60
    max_per_document: int = 2
    top_k_default: int = 5
    top_k_max: int = 20
    fts_config: str = "english"
    vector_index: str = "none"

    near_duplicate_ratio: int = 95
    index_versions_kept: int = 2
    bronze_retention_days: int = 30
    unresolved_alert_days: int = 3
    sandbox_ttl_days: int = 30

    api_host: str = "127.0.0.1"
    api_port: int = 8080
    latency_sample_size: int = 200

    masking_salt: str = "dev-only-salt"
    inject_defects: bool | None = None
    log_level: str = "INFO"

    # ------------------------------------------------------------------ derived
    @property
    def defects_on(self) -> bool:
        return self.inject_defects if self.inject_defects is not None else self.environment != "prod"

    @property
    def root(self) -> Path:
        p = Path(self.workdir)
        return p if p.is_absolute() else (ROOT / p).resolve()

    def path(self, *parts: str) -> Path:
        p = self.root.joinpath(*parts)
        return p

    # ------------------------------------------------------------------ simulated clock
    @property
    def state_file(self) -> Path:
        return self.path("state", "sim_state.json")

    def day_start(self, day: int) -> datetime:
        return datetime.combine(self.start_date + timedelta(days=day), datetime.min.time())

    def day_end(self, day: int) -> datetime:
        return self.day_start(day) + timedelta(hours=23, minutes=59)

    def sim_date_of_day(self, day: int) -> date:
        return self.start_date + timedelta(days=day)


@lru_cache(maxsize=None)
def _load_cached(path: str, env_snapshot: tuple) -> Settings:
    data = tomllib.loads(Path(path).read_text())
    # env vars win over the file: drop file keys that have an env override
    for k in list(data):
        if f"SAI_{k.upper()}" in os.environ:
            data.pop(k)
    return Settings(**data)


def load_settings(path: str | Path | None = None) -> Settings:
    path = str(path or os.environ.get("SAI_CONFIG") or ROOT / "config" / "settings.toml")
    snap = tuple(sorted((k, v) for k, v in os.environ.items() if k.startswith("SAI_")))
    return _load_cached(path, snap)


# ---------------------------------------------------------------------- naming (the only place names are built)
class Names:
    """catalog = layer + environment (video chapter 3). Nothing else in the code base types a catalog name."""

    def __init__(self, s: Settings):
        self.env = s.environment

    def catalog(self, layer: str) -> str:
        return f"{layer}_{self.env}"

    def fq(self, layer: str, schema: str, table: str) -> str:
        return f"{self.catalog(layer)}.{schema}.{table}"

    @property
    def sandbox(self) -> str:
        return f"sandbox_{self.env}"

    @property
    def oltp_db(self) -> str:
        return "helpdesk_oltp" if self.env == "dev" else f"helpdesk_oltp_{self.env}"

    @property
    def platinum_db(self) -> str:
        return self.catalog("platinum")

    def lake_catalogs(self) -> list[str]:
        return [self.catalog(layer) for layer in LAKE_LAYERS] + [self.sandbox]


def sql_names(s: Settings) -> dict[str, str]:
    n = Names(s)
    return {"bronze": n.catalog("bronze"), "silver": n.catalog("silver"), "gold": n.catalog("gold"),
            "sandbox": n.sandbox}


# ---------------------------------------------------------------------- seeded random streams
def rng(seed: int, *parts) -> random.Random:
    """Every random choice uses a stream seeded by seed, the simulated day and the entity (blueprint 7.3)."""
    h = hashlib.sha256("|".join([str(seed), *map(str, parts)]).encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def hmac_hex(salt: str, value) -> str:
    import hmac
    return hmac.new(salt.encode(), str(value).encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------- scale profiles (blueprint 7.1)
PROFILES = {
    "dev": dict(customers=800, agents=10, scenarios=3, tickets=2000, eval_queries=200, daily_tickets=300,
                initial_share=0.6),
    "demo": dict(customers=8000, agents=40, scenarios=22, tickets=30000, eval_queries=2000, daily_tickets=3000,
                 initial_share=0.6),
    "stress": dict(customers=80000, agents=120, scenarios=88, tickets=200000, eval_queries=5000,
                   daily_tickets=20000, initial_share=0.6),
}


def profile(s: Settings) -> dict:
    return PROFILES[s.scale_profile]
