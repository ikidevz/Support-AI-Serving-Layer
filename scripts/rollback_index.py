"""Roll back: make the most recent retired index version active again (blue/green swap)."""
import _bootstrap  # noqa: F401
import sys

from src.platinum.index import rollback
from src.runtime import run_script


def step(ctx):
    r = rollback(ctx.s)
    return f"Rolled back: index {r['active']} is active again (index {r['was']} retired)."


if __name__ == "__main__":
    sys.exit(run_script("rollback_index", step))
