#!/usr/bin/env python3
"""sai.py: the single command-line entry point of the Support AI serving layer.

    python3 sai.py <command> [options]        python3 sai.py -h        python3 sai.py <command> -h

Setup:     install, up, down, status, logs, check
Pipeline:  run, stage <id>, rollback, baseline, api
Cleanup:   reset
Docs:      tree
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
COMPOSE = ROOT / "docker-compose.yml"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.envfile import load_dotenv  # noqa: E402  (standard library only, safe before `install`)

load_dotenv(ROOT / ".env")

REQUIRED_PACKAGES = [("duckdb", "duckdb"), ("polars", "polars"), ("pyarrow", "pyarrow"), ("psycopg", "psycopg[binary]"),
                     ("pgvector", "pgvector"), ("pydantic", "pydantic"), ("pydantic_settings", "pydantic-settings"),
                     ("yaml", "pyyaml"), ("ftfy", "ftfy"), ("rapidfuzz", "rapidfuzz"), ("numpy", "numpy"),
                     ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("httpx", "httpx"), ("Iki_PII_Masker", "iki-pii-masker")]
EXTRAS = {"embeddings": ["fastembed>=0.3"], "minilake": ["databricks-sdk>=0.30", "minilake>=1.9"]}


# ------------------------------------------------------------------------------------------------ helpers
def say(msg: str = "") -> None:
    print(msg, flush=True)


def run(cmd: list[str], env: dict | None = None) -> int:
    say("$ " + " ".join(cmd))
    try:
        return subprocess.call(cmd, cwd=ROOT, env=env)
    except FileNotFoundError:
        say(f"Command not found: {cmd[0]}")
        return 127


def child_env(args: argparse.Namespace) -> dict:
    """Translate command-line options into the SAI_<KEY> variables the code reads (CLI beats environment beats .env)."""
    env = dict(os.environ)
    pairs = {"env": "SAI_ENVIRONMENT", "profile": "SAI_SCALE_PROFILE", "days": "SAI_DAYS_TO_SIMULATE", "lake": "SAI_LAKE_BACKEND",
             "embedding": "SAI_EMBEDDING_BACKEND", "replay": "SAI_RUN_DATE"}
    for attr, var in pairs.items():
        value = getattr(args, attr, None)
        if value is not None:
            env[var] = str(value)
    if getattr(args, "no_defects", False):
        env["SAI_INJECT_DEFECTS"] = "false"
    return env


def compose(*parts: str) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE), *parts]


def find_script(stage: str) -> Path:
    """Accepts `05`, `5`, `build_silver` or `05_build_silver` (with or without .py)."""
    key = stage.lower().removesuffix(".py")
    files = [p for p in sorted(SCRIPTS.glob("*.py")) if not p.name.startswith("_")]
    for p in files:
        if p.stem == key:
            return p
    for p in files:
        if key.isdigit() and p.stem.split("_", 1)[0] == key.zfill(2):
            return p
    for p in files:
        if p.stem.split("_", 1)[-1] == key:
            return p
    names = ", ".join(p.stem for p in files)
    raise SystemExit(f"Unknown stage {stage!r}. Available: {names}")


def add_common(sp: argparse.ArgumentParser, everything: bool = True) -> None:
    sp.add_argument("--env", choices=["dev", "test", "prod"], help="target environment (SAI_ENVIRONMENT)")
    sp.add_argument("--lake", choices=["duckdb", "minilake"], help="lake backend (SAI_LAKE_BACKEND)")
    sp.add_argument("--embedding", choices=["hashing", "fastembed"], help="embedding backend (SAI_EMBEDDING_BACKEND)")
    if everything:
        sp.add_argument("--profile", choices=["dev", "demo", "stress"], help="data volume (SAI_SCALE_PROFILE)")
        sp.add_argument("--days", type=int, help="simulated business days (SAI_DAYS_TO_SIMULATE)")
        sp.add_argument("--no-defects", action="store_true", help="do not inject the test defects (SAI_INJECT_DEFECTS=false)")
        sp.add_argument("--replay", metavar="YYYY-MM-DD", help="redo processing as of this simulated date (SAI_RUN_DATE)")


# ------------------------------------------------------------------------------------------------ setup commands
def cmd_install(a: argparse.Namespace) -> int:
    rc = run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])
    extra = [pkg for name in (["embeddings"] if a.embeddings else []) + (["minilake"] if a.minilake else []) for pkg in EXTRAS[name]]
    if rc == 0 and extra:
        rc = run([sys.executable, "-m", "pip", "install", *extra])
    if rc == 0:
        say("\nDone. Next: cp .env.example .env   then   python3 sai.py up   and   python3 sai.py check")
    return rc


def cmd_up(a: argparse.Namespace) -> int:
    parts = (["--profile", "minilake"] if a.minilake else []) + ["up", "-d"] + ([] if a.no_wait else ["--wait"]) + \
            ["postgres"] + (["minilake"] if a.minilake else [])
    return run(compose(*parts))


def cmd_down(a: argparse.Namespace) -> int:
    return run(compose("--profile", "minilake", "--profile", "api", "down", *(["-v"] if a.volumes else [])))


def cmd_status(a: argparse.Namespace) -> int:
    return run(compose("--profile", "minilake", "--profile", "api", "ps"))


def cmd_logs(a: argparse.Namespace) -> int:
    return run(compose("logs", "-f", "--tail", "100", *([a.service] if a.service else [])))


def _tcp(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def cmd_check(a: argparse.Namespace) -> int:
    bad = 0

    def line(good: bool | None, name: str, detail: str = "", required: bool = True) -> None:
        nonlocal bad
        tag = "ok  " if good else ("warn" if not required else "FAIL")
        if not good and required:
            bad += 1
        say(f"[{tag}] {name}" + (f": {detail}" if detail else ""))

    line(sys.version_info >= (3, 11), "Python 3.11 or newer", sys.version.split()[0])
    missing = [pip for mod, pip in REQUIRED_PACKAGES if importlib.util.find_spec(mod) is None]
    line(not missing, "Python packages", "all present" if not missing else "missing: " + ", ".join(missing) + "  ->  python3 sai.py install")
    s = None
    if not missing:
        try:
            from src.settings import load_settings
            s = load_settings()
            line(True, "Configuration", f"environment={s.environment}, lake={s.lake_backend}, embedding={s.embedding_backend}, workdir={s.root}")
        except Exception as e:  # noqa: BLE001
            line(False, "Configuration", f"{type(e).__name__}: {e}")
    if s is not None and s.embedding_backend == "fastembed":
        line(importlib.util.find_spec("fastembed") is not None, "fastembed (embedding_backend=fastembed)",
             "present" if importlib.util.find_spec("fastembed") else "missing  ->  python3 sai.py install --embeddings   (or use --embedding hashing)")
    if s is not None and s.lake_backend == "minilake":
        line(importlib.util.find_spec("databricks") is not None and importlib.util.find_spec("minilake") is not None,
             "databricks-sdk and minilake (lake_backend=minilake)", "python3 sai.py install --minilake if missing")
        u = urlparse(s.minilake_host)
        line(_tcp(u.hostname or "localhost", u.port or 8000), f"MiniLake {s.minilake_host}", "start it with: python3 sai.py up --minilake")
    docker_ok = shutil.which("docker") is not None and subprocess.call(["docker", "compose", "version"], stdout=subprocess.DEVNULL,
                                                                        stderr=subprocess.DEVNULL) == 0
    line(docker_ok, "Docker with the Compose plugin", "needed only for `up`; any PostgreSQL 16 with pgvector works instead", required=False)
    host, port = os.environ.get("PG_HOST", "localhost"), int(os.environ.get("PG_PORT", "5432"))
    line(_tcp(host, port), f"PostgreSQL {host}:{port}", "start it with: python3 sai.py up")
    say("\nEnvironment is ready." if not bad else f"\n{bad} problem(s) found.")
    return 1 if bad else 0


# ------------------------------------------------------------------------------------------------ pipeline commands
def cmd_run(a: argparse.Namespace) -> int:
    cmd = [sys.executable, str(SCRIPTS / "run_all.py")] + (["--fresh"] if a.fresh else []) + (["--record-baseline"] if a.record_baseline else [])
    rc = run(cmd, child_env(a))
    if rc == 2:
        say("\nStopped: a stage was blocked by a quality gate (exit code 2). Read the BLOCKED message above, fix the cause,\n"
            "then re-run that stage with `python3 sai.py stage <id>` and continue with the following stages (see the stage table in README.md).")
    return rc


def cmd_stage(a: argparse.Namespace) -> int:
    script = find_script(a.stage)
    return run([sys.executable, str(script), *a.extra], child_env(a))   # a.extra = options this CLI does not know, passed through


def cmd_rollback(a: argparse.Namespace) -> int:
    return run([sys.executable, str(SCRIPTS / "rollback_index.py")], child_env(a))


def cmd_baseline(a: argparse.Namespace) -> int:
    return run([sys.executable, str(SCRIPTS / "record_baseline.py")], child_env(a))


def cmd_api(a: argparse.Namespace) -> int:
    return run([sys.executable, str(SCRIPTS / "15_run_api.py")], child_env(a))


def cmd_reset(a: argparse.Namespace) -> int:
    env = child_env(a)
    target = env.get("SAI_ENVIRONMENT", "dev")
    if target == "prod":
        say("Refusing to reset the prod environment.")
        return 2
    if not a.yes and input(f"Delete ALL data of environment '{target}' (databases, lake, generated files)? [y/N] ").strip().lower() != "y":
        say("Cancelled.")
        return 1
    return run([sys.executable, str(SCRIPTS / "reset_everything.py"), "--yes"], env)


def cmd_tree(a: argparse.Namespace) -> int:
    return run([sys.executable, str(ROOT / "tools" / "make_tree.py")])


# ------------------------------------------------------------------------------------------------ parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python3 sai.py", description="Support AI serving layer: one entry point for setup, pipeline and maintenance.")
    sub = p.add_subparsers(dest="command", metavar="<command>", required=True)

    sp = sub.add_parser("install", help="install Python dependencies from requirements.txt")
    sp.add_argument("--embeddings", action="store_true", help="also install fastembed (real local embedding model)")
    sp.add_argument("--minilake", action="store_true", help="also install databricks-sdk and minilake")
    sp.set_defaults(fn=cmd_install)

    sp = sub.add_parser("up", help="start PostgreSQL + pgvector (docker compose up -d --wait)")
    sp.add_argument("--no-wait", action="store_true", help="do not wait for the health check")
    sp.add_argument("--minilake", action="store_true", help="also start the MiniLake emulator container")
    sp.set_defaults(fn=cmd_up)

    sp = sub.add_parser("down", help="stop the containers")
    sp.add_argument("-v", "--volumes", action="store_true", help="also delete the database volume")
    sp.set_defaults(fn=cmd_down)

    sub.add_parser("status", help="show container status").set_defaults(fn=cmd_status)
    sp = sub.add_parser("logs", help="follow container logs")
    sp.add_argument("service", nargs="?", choices=["postgres", "minilake", "api"], help="service name (default: all)")
    sp.set_defaults(fn=cmd_logs)
    sub.add_parser("check", help="check Python, packages, configuration, Docker and service ports").set_defaults(fn=cmd_check)

    sp = sub.add_parser("run", help="run the whole pipeline (01-03, then each simulated day 04-14, then 16, 17, 18)")
    sp.add_argument("--fresh", action="store_true", help="reset the environment first (recommended for a clean run)")
    sp.add_argument("--record-baseline", action="store_true", help="demo only: record evaluation thresholds from the first measured run")
    add_common(sp)
    sp.set_defaults(fn=cmd_run)

    sp = sub.add_parser("stage", help="run one stage, e.g. 05, build_silver or 05_build_silver")
    sp.add_argument("stage", help="stage number or name (see the stage table in README.md)")
    add_common(sp)
    sp.set_defaults(fn=cmd_stage)

    for name, fn, helptext in [("rollback", cmd_rollback, "make the previous index version active again"),
                               ("baseline", cmd_baseline, "record evaluation thresholds from the latest measured run"),
                               ("api", cmd_api, "run the retrieval API (same as: stage 15)")]:
        sp = sub.add_parser(name, help=helptext)
        add_common(sp, everything=False)
        sp.set_defaults(fn=fn)

    sp = sub.add_parser("reset", help="delete all data of an environment (asks first; refuses prod)")
    sp.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    add_common(sp, everything=False)
    sp.set_defaults(fn=cmd_reset)

    sub.add_parser("tree", help="regenerate docs/STRUCTURE.md and the repository map in README.md").set_defaults(fn=cmd_tree)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)
    if unknown and args.command != "stage":
        parser.error("unrecognized arguments: " + " ".join(unknown))
    args.extra = unknown
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
