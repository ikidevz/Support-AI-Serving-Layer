"""06: load extracts, knowledge files and product files into bronze with lineage; file registry; drift check."""
import _bootstrap  # noqa: F401
import sys

from src.pipeline.bronze import load_bronze
from src.runtime import run_script


def step(ctx):
    r = load_bronze(ctx)
    note = f", {r['expired_eligible']} rows past retention (report only)" if r[
        "expired_eligible"] else ""
    return f"Bronze loaded: {r['files']} files, {r['rows']:,} rows, {r['drift']} drift events, {r['skipped']} files already loaded{note}."


if __name__ == "__main__":
    sys.exit(run_script("06_load_bronze", step))
