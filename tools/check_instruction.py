"""Run every `# try-it:` code block in INSTRUCTION.md and compare its output with the expected-output block that follows.
Keeps the guide honest: if the code changes, this fails until the guide is updated.   Run: python tools/check_instruction.py"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERN = re.compile(r"```python\n# try-it: (\w+)\n(.*?)```\n```text\n(.*?)```", re.S)


def main() -> int:
    guide = ROOT / "INSTRUCTION.md"
    if not guide.exists():
        print("INSTRUCTION.md is not in the repository root (the previous arrangement is parked in bin/). Nothing to check.")
        return 0
    text = guide.read_text()
    blocks = PATTERN.findall(text)
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), SAI_ENVIRONMENT="dev", SAI_WORKDIR=tempfile.mkdtemp(prefix="sai_doc_"))
    env.pop("SAI_LAKE_BACKEND", None)
    failed = 0
    for name, code, expected in blocks:
        code = code.replace("\n", "\n", 1)
        p = subprocess.run([sys.executable, "-c", f"# try-it: {name}\n{code}"], cwd=ROOT, env=env, capture_output=True, text=True)
        got, want = p.stdout.strip(), expected.strip()
        ok = p.returncode == 0 and got == want
        print(f"[{'ok ' if ok else 'FAIL'}] {name}")
        if not ok:
            failed += 1
            print(f"  expected:\n    " + want.replace("\n", "\n    ") + f"\n  got (rc={p.returncode}):\n    " + (got or p.stderr.strip()[-400:]).replace("\n", "\n    "))
    print(f"{len(blocks) - failed} of {len(blocks)} guide examples verified")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
