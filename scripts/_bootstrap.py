"""Imported first by every script: puts the repository root on sys.path (so `import src...` works when a script is run
directly) and loads .env. The normal way to run things is `python3 sai.py ...`, which does the same."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.envfile import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
