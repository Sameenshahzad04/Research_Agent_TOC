"""SQLite-backed Document Store:
- Persists parsed TOC outlines and section chunks in SQLite (data/doc_index.db).
- Only re-parses a file in docs/ if it is new or its modified timestamp changed.
- No hardcoded TOCs: everything is dynamically extracted from the real documents.
"""
import json
import sqlite3
from pathlib import Path
from typing import Dict, Any, List, Optional
from config import BASE_DIR, DOCS_DIR
from extractor import (
    TableExtractor,
    extract_pdf_toc_and_sections,
    extract_text_from_docx,
    extract_docx_toc_and_sections,
    extract_text_from_txt,
)
import os
import shutil

# DB_PATH = BASE_DIR / "data" / "doc_index.db"
is_vercel = bool(os.environ.get("VERCEL"))
default_db_path = Path("/tmp/doc_index.db") if is_vercel else (BASE_DIR / "data" / "doc_index.db")
DB_PATH = Path(os.getenv("DOC_INDEX_DB_PATH", str(default_db_path)))


def seed_docs() -> None:
    """On Vercel, copy the PDFs committed in docs/ into the writable /tmp/docs."""
    if not os.environ.get("VERCEL") or not DOCS_DIR.exists():
        return
    target = Path("/tmp/docs")
    target.mkdir(parents=True, exist_ok=True)
    for source in DOCS_DIR.iterdir():
        if source.is_file() and not (target / source.name).exists():
            shutil.copy2(source, target / source.name)


class DocStore:
    def __init__(self, docs_dir: Path = DOCS_DIR, db_path: Path = DB_PATH):
        default_docs_dir = Path(docs_dir) if docs_dir is not None else DOCS_DIR
        if os.environ.get("VERCEL"):
            default_docs_dir = Path("/tmp/docs")
        self.docs_dir = default_docs_dir

        resolved_db = Path(db_path) if db_path is not None else DB_PATH
        if os.environ.get("VERCEL") and str(resolved_db).startswith("/var/task"):
            resolved_db = Path("/tmp/doc_index.db")
        self.db_path = resolved_db

        self.table_extractor = TableExtractor()
        self._init_db()
        self.sync_docs()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    file_mtime REAL NOT NULL
                )
            """)

            # If old sections table exists without sort_order, drop it so it rebuilds cleanly
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(sections)").fetchall()]
            if cols and "sort_order" not in cols:
                conn.execute("DROP TABLE IF EXISTS sections")
                conn.execute("DELETE FROM documents")


            conn.execute("""
                CREATE TABLE IF NOT EXISTS sections (
                    doc_id TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    sort_order INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    pages_json TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    content TEXT NOT NULL,
                    PRIMARY KEY (doc_id, section_id),
                    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
                )
            """)

    def sync_docs(self):
        """Syncs docs/ folder with SQLite: parses only new or modified files."""
        if not self.docs_dir.exists():
            self.docs_dir.mkdir(parents=True, exist_ok=True)
            return

        current_files = {f.name: f for f in self.docs_dir.iterdir() if f.is_file()}

        with self._get_conn() as conn:
            rows = conn.execute("SELECT doc_id, file_mtime FROM documents").fetchall()
            stored_mtimes = {r["doc_id"]: r["file_mtime"] for r in rows}

            # Remove deleted files from DB
            for old_id in set(stored_mtimes.keys()) - set(current_files.keys()):
                conn.execute("DELETE FROM sections WHERE doc_id = ?", (old_id,))
                conn.execute("DELETE FROM documents WHERE doc_id = ?", (old_id,))

            # Parse new or modified files
            for doc_id, file_path in current_files.items():
                mtime = file_path.stat().st_mtime
                if doc_id not in stored_mtimes or stored_mtimes[doc_id] != mtime:
                    self._index_file(conn, file_path, mtime)

    def _index_file(self, conn: sqlite3.Connection, f: Path, mtime: float):
        ext = f.suffix.lower()
        doc_id = f.name
        tables = self.table_extractor.extract_all_tables(f)

        if ext == ".pdf":
            title, outline, sections = extract_pdf_toc_and_sections(f, tables)
        elif ext in [".docx", ".doc"]:
           title, outline, sections = extract_docx_toc_and_sections(f, tables)
        elif ext == ".txt":
            text = extract_text_from_txt(f)
            title = f.stem
            outline = [{"section_id": "full_doc", "title": f.stem, "pages": [], "summary": text[:180] + "..."}]
            sections = {"full_doc": {"title": f.stem, "content": text}}
        else:
            return

        conn.execute("DELETE FROM sections WHERE doc_id = ?", (doc_id,))
        conn.execute(
            "INSERT OR REPLACE INTO documents (doc_id, title, file_mtime) VALUES (?, ?, ?)",
            (doc_id, title, mtime),
        )
        for idx, item in enumerate(outline, start=1):
            sec_id = item["section_id"]
            conn.execute(
                """INSERT INTO sections (doc_id, section_id, sort_order, title, pages_json, summary, content)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    doc_id,
                    sec_id,
                    idx,
                    item["title"],
                    json.dumps(item.get("pages", [])),
                    item.get("summary", ""),
                    sections[sec_id]["content"],
                ),
            )

    def reload(self):
        self.sync_docs()

    def get_catalog(self) -> List[Dict[str, Any]]:
        self.sync_docs()
        with self._get_conn() as conn:
            docs = conn.execute("SELECT doc_id, title FROM documents").fetchall()
            catalog = []
            for d in docs:
                secs = conn.execute(
                    """SELECT section_id, title, pages_json, summary
                       FROM sections
                       WHERE doc_id = ?
                       ORDER BY sort_order ASC""",
                    (d["doc_id"],),
                ).fetchall()

                outline = [
                    {
                        "section_id": s["section_id"],
                        "title": s["title"],
                        "pages": json.loads(s["pages_json"]),
                        "summary": s["summary"],
                    }
                    for s in secs
                ]
                catalog.append({
                    "doc_id": d["doc_id"],
                    "title": d["title"],
                    "total_sections": len(outline),
                    "outline": outline,
                })
            return catalog

    def find_relevant_outlines(
        self, query: str, doc_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        catalog = self.get_catalog()

        if doc_id:
            return [doc for doc in catalog if doc["doc_id"] == doc_id]

        words = [w.lower() for w in query.split() if len(w) > 2]
        if not words:
            return catalog

        results = []
        for doc in catalog:
            doc_match = any(w in doc.get("title", "").lower() for w in words)
            matching_sections = [
                sec
                for sec in doc.get("outline", [])
                if doc_match
                or any(w in f"{sec['title']} {sec['summary']}".lower() for w in words)
            ]
            if matching_sections:
                results.append({
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "outline": matching_sections,
                })

        return results if results else catalog

    def get_section(self, doc_id: str, section_id: str) -> Optional[Dict[str, Any]]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT title, content FROM sections WHERE doc_id = ? AND section_id = ?",
                (doc_id, section_id),
            ).fetchone()
            if not row:
                return None
            return {"title": row["title"], "content": row["content"]}


seed_docs()

doc_store = DocStore()