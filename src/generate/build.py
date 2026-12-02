"""Script 01 logic: run the topic-bank lint, build truth, write fixtures/truth and the evaluation set."""
from __future__ import annotations

import csv

import polars as pl

from ..masking import mask_text
from ..settings import Settings
from . import topic_bank as tb
from . import truth as T


def make_truth(s: Settings) -> dict:
    errs = tb.lint()
    if errs:
        raise RuntimeError("topic bank lint failed:\n  " + "\n  ".join(errs[:10]))
    tr = T.build_all(s)
    d = s.path("fixtures", "truth")
    d.mkdir(parents=True, exist_ok=True)
    for name, key in [("customers", "customers"), ("agents", "agents"), ("tickets", "tickets"),
                      ("messages", "messages"), ("articles", "articles"), ("article_versions", "article_versions"),
                      ("releases", "releases"), ("products", "products"), ("topics", "topics")]:
        T.to_parquet(tr[key], d / f"{name}.parquet")
    ev = T.build_eval_set(s, tr, lambda x: mask_text(_light_clean(x))[0])
    e = s.path("fixtures", "eval")
    e.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(ev, infer_schema_length=None).write_parquet(e / "eval_set.parquet")
    c = s.path("fixtures", "ledger")
    c.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(tr["canaries"], infer_schema_length=None).write_parquet(c / "canary_registry.parquet")
    ref = s.path("fixtures", "reference")
    ref.mkdir(parents=True, exist_ok=True)
    with open(ref / "topic_tag_map.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tag", "topic_id"])
        w.writerows(tb.tag_map())
    with open(ref / "topics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["topic_id", "title", "product_area"])
        w.writeheader()
        w.writerows(tr["topics"])
    return {"topics": len(tr["topics"]), "articles": len(tr["articles"]), "article_versions": len(tr["article_versions"]),
            "tickets": len(tr["tickets"]), "messages": len(tr["messages"]), "eval_queries": len(ev),
            "canaries": len(tr["canaries"])}


def _light_clean(text: str) -> str:
    """The eval query is the masked opening message: drop mobile signature lines like silver does."""
    return "\n".join(x for x in text.split("\n") if not x.startswith("Sent from my")).strip()
