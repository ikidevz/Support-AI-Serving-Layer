"""07: redact erased customers' rows in bronze landing files and tables; record every rewrite (B-04)."""
import _bootstrap  # noqa: F401
import sys

from src.pipeline.bronze import apply_erasures, erased_text_left
from src.quality.checks import record, _res
from src.runtime import Blocked, run_script


def step(ctx):
    r = apply_erasures(ctx)
    left = erased_text_left(ctx)
    record(ctx, [_res("B-04", "bronze", "blocking", left == 0,
           left, "erased customers' text still in bronze")])
    if left:
        raise Blocked(
            f"B-04: {left} bronze rows of erased customers still hold personal text")
    return f"Erasures applied: {r['customers']} customer(s) erased in total; {r['files_rewritten']} bronze file(s) rewritten this run."


if __name__ == "__main__":
    sys.exit(run_script("07_apply_erasures", step))
