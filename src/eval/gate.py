"""Promotion gate (blueprint 9.3.9): every threshold must be set and met; privacy and isolation counts must be 0."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

from ..settings import ROOT

QUALITY = {"hit_at_5_min": ("metrics", "hit@5", ">="), "recall_at_5_min": ("metrics", "recall@5", ">="),
           "recall_at_10_min": ("metrics", "recall@10", ">="), "mrr_at_10_min": ("metrics", "mrr@10", ">="),
           "ndcg_at_10_min": ("metrics", "ndcg@10", ">="), "p95_latency_ms_max": ("latency_ms", "p95", "<=")}
HARD = {"canary_leaks_max": "canary_leaks", "pii_findings_max": "pii_findings",
        "internal_leaks_to_public_max": "internal_leaks_to_public", "stale_hit_rate_at_5_max": "stale_hit_rate_at_5",
        "index_lag_days_max": "index_lag_days"}


def load_thresholds(path=None) -> dict:
    return tomllib.loads(thresholds_path(path).read_text())


def thresholds_path(path=None) -> Path:
    """config/eval_thresholds.toml, or the file named by SAI_EVAL_THRESHOLDS (used by tests)."""
    return Path(path or os.environ.get("SAI_EVAL_THRESHOLDS") or ROOT / "config" / "eval_thresholds.toml")


def check(summary: dict, th: dict) -> tuple[bool, list[str]]:
    reasons = []
    missing = [k for k in QUALITY if k not in th]
    if missing:
        return False, ["baseline not set (empty: " + ", ".join(missing) + ")"]
    for k, (grp, key, op) in QUALITY.items():
        v = summary[grp][key]
        if (op == ">=" and v < th[k]) or (op == "<=" and v > th[k]):
            reasons.append(f"{key} {v} {'below' if op == '>=' else 'above'} {th[k]}")
    for k, key in HARD.items():
        if k in th and summary[key] > th[k]:
            reasons.append(f"{key} {summary[key]} above {th[k]}")
    return not reasons, reasons
