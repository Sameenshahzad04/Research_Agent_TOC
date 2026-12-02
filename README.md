# TOC-Driven Document Research Agent

An Agentic RAG system built with **LangGraph**, **FastAPI**, and **SQLite** that answers questions from structured documents (PDF, DOCX, TXT) **without a vector database**.

Instead of chunking documents into arbitrary embeddings, the system dynamically extracts each document's **Table of Contents (TOC)**, stores sections and Markdown-converted tables in SQLite, and lets a LangGraph agent fetch only the exact sections it needs.

---

## Key Features

- **No Vector DB Needed:** Uses each document's real Table of Contents (PDF bookmarks, printed TOC pages, or page-by-page fallback).
- **Persistent SQLite Index (`data/doc_index.db`):** Parses documents once and tracks file modification times (`file_mtime`) so unchanged files are never re-parsed.
- **Table Extraction:** Automatically detects tables in PDFs/DOCX files and converts them to GitHub-flavored Markdown.
- **Dynamic Document Discovery:** Drop any `.pdf`, `.docx`, or `.txt` file into `docs/` (or upload via API) and it is automatically indexed.
- **LangGraph Agent Loop:** Inspects relevant TOC outlines in the system prompt, calls `fetch_section_chunk(doc_id, section_id)`, and returns cited answers.

---

## Project Structure

```text
Research agent TOC/
├── docs/                                  # Drop your PDF, DOCX, or TXT files here
│   └── HEC-UG-Education-Policy-2023.pdf   # Example: HEC Undergraduate Education Policy (V 1.1)
├── data/
│   └── doc_index.db                       # Auto-generated SQLite database (outlines + section text)
├── src/
│   ├── config.py                          # Paths, .env loading, and LLM/OpenRouter settings
│   ├── extractor.py                       # Dynamic TOC, text, and Markdown table extraction
│   ├── doc_store.py                       # SQLite persistence, sync_docs(), outline & section queries
│   ├── agent.py                           # LangGraph workflow (agent_reasoner + fetch_section_chunk tool)
│   └── main.py                            # FastAPI server (/chat, /documents, /documents/upload)
├── static/                                # Frontend UI files (if served)
├── .env.example                           # Environment variable template
├── requirements.txt                       # Python dependencies
└── README.md
```

---

## How It Works

1. **Index (`src/doc_store.py` & `src/extractor.py`):**  
   On startup or upload, `sync_docs()` scans `docs/` for new or modified files, extracts the real TOC + section text + Markdown tables, and stores them in `data/doc_index.db`.
2. **Outline Lookup (`find_relevant_outlines`):**  
   When a user sends a query to `POST /chat`, the backend queries SQLite for matching TOC entries (titles, page numbers, summaries—not full text) and injects them into the agent's system prompt.
3. **On-Demand Retrieval (`fetch_section_chunk`):**  
   The LangGraph agent selects the relevant `doc_id` and `section_id`, calls `fetch_section_chunk(doc_id, section_id)` to read that exact section from SQLite, and synthesizes a cited response.

---

## Setup & Running (with `uv`)

### 1. Install Dependencies
```bash
uv pip install fastapi uvicorn langgraph langchain-core langchain-openai pydantic python-dotenv pypdf pymupdf pdfplumber tabulate python-docx python-multipart
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and add your API key:
```env
OPENROUTER_API_KEY=your_api_key_here
OPENROUTER_MODEL=openai/gpt-4o-mini
URL=https://openrouter.ai/api/v1
```
*(Standard `OPENAI_API_KEY` and `MODEL_NAME` are also supported.)*

### 3. Start the Server
```bash
uv run uvicorn src.main:app --reload --port 8000
```

---

## API Endpoints

- **Swagger UI:** [http://localhost:8000/docs](http://localhost:8000/docs)
- `GET /` — Health check and indexed document summary
- `GET /documents` — List all indexed documents and their TOC outlines
- `GET /documents/{doc_id}/sections/{section_id}` — Inspect raw text and tables for a section
- `POST /documents/upload` — Upload a new `.pdf` or `.docx` file to `docs/`
- `POST /chat` — Ask a question:
  ```json
  {
    "message": "What are the General Education credit hour requirements?",
    "history": []
  }
  ```
