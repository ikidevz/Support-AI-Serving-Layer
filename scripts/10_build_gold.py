"""10: build the certified gold marts, including ai_ready_document."""
import _bootstrap  # noqa: F401
import sys

from src.pipeline.gold import build_gold
from src.runtime import run_script


def step(ctx):
    r = build_gold(ctx)
    return f"Gold built: {len(r)} tables; {r['ai_ready_document']:,} documents ready for platinum."


if __name__ == "__main__":
    sys.exit(run_script("10_build_gold", step))
