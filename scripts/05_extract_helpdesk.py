"""05: incremental watermark extraction of the helpdesk OLTP database into parquet files."""
import _bootstrap  # noqa: F401
import sys

from src.helpdesk.extractor import extract_helpdesk
from src.runtime import run_script


def step(ctx):
    r = extract_helpdesk(ctx.s, ctx.day)
    extra = f" ({r['withheld']} ticket row(s) held for the next cycle)" if r["withheld"] else ""
    return f"Extracted {r['rows']:,} changed rows into {len(r['files'])} files{extra}."


if __name__ == "__main__":
    sys.exit(run_script("05_extract_helpdesk", step))
