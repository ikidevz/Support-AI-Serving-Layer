"""03: render knowledge-base and product-catalog files; inject D-D06; plant canaries in article bodies."""
import _bootstrap  # noqa: F401
import sys

import polars as pl

from src.generate import truth as T
from src.generate.knowledge import render_initial
from src.ledger import DefectLedger
from src.runtime import Blocked, run_script


def step(ctx):
    s = ctx.s
    d = s.path("fixtures", "truth")
    arts = pl.read_parquet(d / "articles.parquet").to_dicts()
    vers = pl.read_parquet(d / "article_versions.parquet").to_dicts()
    for v in vers:
        v["published_on"] = v["published_on"]
    truth = {"articles": [dict(a, tags=list(a["tags"])) for a in arts], "article_versions": vers,
             "topics": pl.read_parquet(d / "topics.parquet").to_dicts(),
             "products": pl.read_parquet(d / "products.parquet").to_dicts(),
             "releases": pl.read_parquet(d / "releases.parquet").to_dicts(),
             "canaries": pl.read_parquet(s.path("fixtures", "ledger", "canary_registry.parquet")).to_dicts()}
    ledger = DefectLedger()
    r = render_initial(s, truth, ledger)
    ledger.write(s, "defect_ledger_knowledge.parquet")
    if not s.path("fixtures", "ledger", "defect_ledger_knowledge.parquet").exists():
        raise Blocked("defect ledger missing")
    return (f"Knowledge files written: {r['articles']} articles, {r['versions']} versions; "
            f"{r['stale_injected']} unflagged stale version(s) injected, {r['canaries_in_articles']} canaries planted.")


if __name__ == "__main__":
    sys.exit(run_script("03_render_knowledge_files", step))
