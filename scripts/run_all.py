"""Run the whole pipeline: truth, source, then for each simulated day extract -> bronze -> silver -> gold -> platinum
-> evaluate -> promote, and finally the serving contract, the standard check and the OLTP-to-OLAP reconciliation.

Normal use goes through the CLI (see README.md, section 5):

  python3 sai.py run --fresh                        # reset the environment first, then run everything
  python3 sai.py run --fresh --record-baseline      # demo: also record evaluation thresholds from the first measured run

Direct use (same effect; options come from the SAI_<KEY> environment variables):

  python3 scripts/run_all.py [--fresh] [--record-baseline]
"""
import _bootstrap  # noqa: F401
import subprocess
import sys
import time
from pathlib import Path

from src.eval.gate import load_thresholds, QUALITY
from src.log import say
from src.settings import load_settings

HERE = Path(__file__).resolve().parent
DAILY = ["05_extract_helpdesk", "06_load_bronze", "07_apply_erasures", "08_build_silver", "09_check_silver", "10_build_gold",
         "11_check_gold", "12_build_platinum_index", "13_evaluate_index", "14_promote_index"]


def run(name: str, tolerate_blocked: bool = False) -> int:
    t = time.time()
    p = subprocess.run([sys.executable, str(
        HERE / f"{name}.py")], capture_output=True, text=True)
    out = (p.stdout or "").strip().splitlines()
    last = out[-1] if out else p.stderr.strip().splitlines()[-1] if p.stderr.strip() else ""
    say(f"[{name}] {last}  ({time.time() - t:.1f}s)")
    if p.returncode == 1 or (p.returncode == 2 and not tolerate_blocked):
        say("\n".join(out[-15:]))
        say(p.stderr[-1500:])
        sys.exit(p.returncode)
    return p.returncode


def main() -> int:
    s = load_settings()
    if "--fresh" in sys.argv:
        subprocess.run([sys.executable, str(
            HERE / "reset_everything.py"), "--yes"], check=True)
    for n in ("01_make_truth", "02_load_helpdesk_database", "03_render_knowledge_files"):
        run(n)
    say("--- day 0: initial load")
    for n in DAILY:
        run(n, tolerate_blocked=(n == "14_promote_index"))
        if n == "13_evaluate_index" and "--record-baseline" in sys.argv:
            if any(k not in load_thresholds() for k in QUALITY):
                run("record_baseline")
    for day in range(1, s.days_to_simulate + 1):
        say(f"--- day {day}")
        run("04_simulate_helpdesk_day")
        for n in DAILY:
            run(n, tolerate_blocked=(n == "14_promote_index"))
    say("--- checks")
    run("16_test_serving_contract")
    run("17_check_standard")
    run("18_reconcile_oltp_to_olap")
    say("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
