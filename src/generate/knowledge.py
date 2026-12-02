"""Render knowledge-base and product-catalog source files (script 03) and daily article edits (D-D10, script 04)."""
from __future__ import annotations

import csv
import glob
import json
from pathlib import Path


from ..ledger import DefectLedger
from ..settings import Settings, rng


def _kb_dir(s: Settings) -> Path:
    d = s.path("source_files", "knowledge_base")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _pc_dir(s: Settings) -> Path:
    d = s.path("source_files", "product_catalog")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _version_row(v: dict) -> dict:
    return {"article_id": v["article_id"], "version": v["version"], "title": v["title"], "status": v["status"],
            "published_on": str(v["published_on"]), "deprecated_on": str(v["deprecated_on"]) if v["deprecated_on"] else None,
            "applies_from_release": v["applies_from_release"], "applies_to_release": v["applies_to_release"],
            "body": v["body"]}


def render_initial(s: Settings, truth: dict, ledger: DefectLedger) -> dict:
    stamp = s.start_date.strftime("%Y%m%d")
    articles = [{"article_id": a["article_id"], "product": a["product"], "tags": a["tags"], "created_on": a["created_on"]}
              for a in truth["articles"]]
    versions = [_version_row(v) for v in truth["article_versions"]]
    # D-D06: in 5% of multi-version articles an old version is still marked `published`
    r = rng(s.seed, "d06")
    by_art: dict[int, list[dict]] = {}
    for v in versions:
        by_art.setdefault(v["article_id"], []).append(v)
    multi = sorted(a for a, vs in by_art.items() if len(vs) >= 2)
    stale = r.sample(multi, max(1, int(0.05 * len(multi)))) if s.defects_on and multi else []
    for aid in stale:
        vs = sorted(by_art[aid], key=lambda x: x["version"])
        vs[-2]["status"], vs[-2]["deprecated_on"] = "published", None
        ledger.add("D-D06", 0, "article_version", f"{aid}:{vs[-2]['version']}", "recoverable", "normalized")
    (_kb_dir(s) / f"articles_{stamp}.json").write_text(json.dumps(articles))
    (_kb_dir(s) / f"article_versions_{stamp}.json").write_text(json.dumps(versions))
    for name, rows, cols in (("topic", truth["topics"], ["topic_id", "title", "product_area"]),
                             ("product", truth["products"], ["product_id", "product_name", "platform"]),
                             ("release", truth["releases"], ["release_id", "product_id", "version", "released_on"])):
        with open(_pc_dir(s) / f"{name}_{stamp}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for row in rows:
                w.writerow({k: row[k] for k in cols})
    return {"articles": len(articles), "versions": len(versions), "stale_injected": len(stale),
            "canaries_in_articles": sum(1 for c in truth["canaries"] if "article_id" in c)}


def _latest_versions(s: Settings) -> dict[int, dict]:
    """Latest known version row per article from the initial file plus any deltas already written."""
    latest: dict[int, dict] = {}
    for f in sorted(glob.glob(str(_kb_dir(s) / "article_versions_*.json"))):
        for v in json.loads(Path(f).read_text()):
            cur = latest.get(v["article_id"])
            if cur is None or v["version"] >= cur["version"]:
                latest[v["article_id"]] = v
    return latest


def render_delta(s: Settings, day: int, ledger: DefectLedger) -> dict:
    """D-D10: 2% of articles get a new version published on this simulated day; the previous one is deprecated."""
    stamp = s.sim_date_of_day(day).strftime("%Y%m%d")
    latest = _latest_versions(s)
    r = rng(s.seed, "d10", day)
    ids = sorted(latest)
    pick = r.sample(ids, max(1, int(0.02 * len(ids)))) if ids else []
    rows = []
    today = s.sim_date_of_day(day)
    for aid in pick:
        old = dict(latest[aid])
        new = dict(old)
        new["version"] = old["version"] + 1
        new["published_on"], new["deprecated_on"], new["status"] = today.isoformat(), None, "published"
        new["applies_to_release"] = None
        new["body"] = old["body"].replace("\n## Notes", " Then verify the result.\n\n## Notes", 1) if "\n## Notes" in old["body"] else old["body"] + " Then verify the result."
        # (the reworded text lands at the end of the Steps section)
        old["status"], old["deprecated_on"] = "deprecated", today.isoformat()
        rows += [old, new]
        ledger.add("D-D10", day, "article", aid, "recoverable", "re_embedded_only_changed", new_version=new["version"])
    (_kb_dir(s) / f"article_versions_{stamp}.json").write_text(json.dumps(rows))
    return {"edited_articles": len(pick), "version_rows": len(rows)}
