"""08: clean, deduplicate, mask and conform bronze into silver; held orphans retried; erased customers handled."""
import _bootstrap  # noqa: F401
import sys

from src.pipeline.silver import build_silver
from src.runtime import run_script


def step(ctx):
    r = build_silver(ctx)
    return (f"Silver built: {r['messages']:,} messages cleaned, {r['duplicates']} duplicates collapsed, "
            f"{r['held']} held, {r['rejected']} rejected, {r['article_versions']} article versions.")


if __name__ == "__main__":
    sys.exit(run_script("08_build_silver", step))
