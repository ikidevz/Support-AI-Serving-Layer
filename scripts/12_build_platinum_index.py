"""12: erasure sweep, chunk, re-scan for PII, embed only what changed, write a candidate index; run P-01..P-06."""
import _bootstrap  # noqa: F401
import sys

from src.platinum.index import build_candidate
from src.runtime import run_script


def step(ctx):
    r = build_candidate(ctx)
    return (f"Index {r['version']} built: {r['chunks']:,} chunks, {r['embedded']:,} re-embedded, {r['reused']:,} reused; "
            f"{r['erased_chunks_removed']} chunks removed for erased tickets.")


if __name__ == "__main__":
    sys.exit(run_script("12_build_platinum_index", step))
