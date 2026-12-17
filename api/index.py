import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# Vercel filesystem is read-only outside /tmp; point SQLite DB to /tmp if on Vercel
if os.environ.get("VERCEL"):
    os.environ.setdefault("DOC_INDEX_DB_PATH", "/tmp/doc_index.db")

from main import app  # noqa: E402, F401