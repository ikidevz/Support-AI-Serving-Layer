"""01: topic bank lint, then truth (topics, products, articles, tickets with labels), evaluation set, canaries."""
import _bootstrap  # noqa: F401
import sys

from src.generate.build import make_truth
from src.runtime import run_script


def step(ctx):
    r = make_truth(ctx.s)
    return (f"Truth ready: {r['topics']} topics, {r['articles']} articles ({r['article_versions']} versions), "
            f"{r['tickets']:,} tickets, {r['eval_queries']} eval queries, {r['canaries']} canaries.")


if __name__ == "__main__":
    sys.exit(run_script("01_make_truth", step))
