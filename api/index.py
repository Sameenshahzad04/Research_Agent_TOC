from pathlib import Path
import os
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"

if os.environ.get("VERCEL"):
    os.environ.setdefault("DOC_INDEX_DB_PATH", "/tmp/doc_index.db")
    Path("/tmp/docs").mkdir(parents=True, exist_ok=True)

for path in (str(ROOT_DIR), str(SRC_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from main import app  