"""FastAPI Server for TOC Document Research Agent."""
from pathlib import Path
import os
import shutil
import sys
from typing import Dict, List, Optional

SRC_DIR = str(Path(__file__).resolve().parent)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel

from agent import agent_app
from config import BASE_DIR, DOCS_DIR
from doc_store import doc_store

app = FastAPI(
    title="HEC Policy & Document Research Agent",
    description="Agentic TOC-based RAG using LangGraph and FastAPI without Vector DB.",
    version="2.0.0",
    debug=True,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Check BASE_DIR / "static" first; fallback to Path(__file__).resolve().parent / "static"
repo_root = Path(__file__).resolve().parent.parent
src_root = Path(__file__).resolve().parent
candidate_static = [repo_root / "static", src_root / "static", BASE_DIR / "static"]
static_dir = next((p for p in candidate_static if (p / "index.html").exists()), repo_root / "static")


is_vercel = bool(os.environ.get("VERCEL"))
docs_dir = Path("/tmp/docs") if is_vercel else DOCS_DIR

if not is_vercel:
    static_dir.mkdir(parents=True, exist_ok=True)
docs_dir.mkdir(parents=True, exist_ok=True)

if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/docs/{filename}")
def serve_document(filename: str):
    """Serve a document for the viewer (works for files uploaded at runtime)."""
    path = docs_dir / Path(filename).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Document not found.")
    return FileResponse(str(path), content_disposition_type="inline", filename=path.name)


class ChatRequest(BaseModel):
    message: str
    history: Optional[List[Dict[str, str]]] = []
    doc_id: Optional[str] = None
    section_id: Optional[str] = None
    page: Optional[int] = None
    selected_text: Optional[str] = None



class SectionRef(BaseModel):
    doc_id: str
    section_id: str


class ChatResponse(BaseModel):
    reply: str
    sections_consulted: List[SectionRef] = []
    relevant_outlines: List[str] = []


# @app.get("/")
# def read_root():
#     return FileResponse(str(static_dir / "index.html"))

@app.get("/")
def read_root():
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"status": "online", "message": "API running, index.html not found"}


@app.get("/health")
def health():
    try:
        catalog = doc_store.get_catalog()
        return {
            "status": "online",
            "service": "TOC Research Agent",
            "documents": [
                {"doc_id": d["doc_id"], "title": d["title"], "sections": d["total_sections"]}
                for d in catalog
            ],
        }
    except Exception as e:
        import traceback
        return {"status": "error", "error": str(e), "traceback": traceback.format_exc()}


@app.get("/documents")
def list_documents():
    """List all documents currently in the docs/ folder with their TOC outlines."""
    return doc_store.get_catalog()


@app.get("/documents/{doc_id}/sections/{section_id}")
def get_section_chunk(doc_id: str, section_id: str):
    """Inspect the text and tables of a specific section chunk."""
    sec = doc_store.get_section(doc_id, section_id)
    if not sec:
        raise HTTPException(status_code=404, detail="Section not found.")
    return {"doc_id": doc_id, "section_id": section_id, **sec}


@app.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)):
    """Upload new PDF, DOCX, or TXT file to the docs/ directory."""
    ext = Path(file.filename).suffix.lower()
    if ext not in {".pdf", ".docx", ".txt"}:
        raise HTTPException(
            status_code=400,
            detail="Only .pdf, .docx, and .txt files are allowed.",
        )

    save_path = docs_dir / file.filename
    with open(save_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    doc_store.reload()
    return {"message": f"Successfully uploaded {file.filename}"}




@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    """Delete a document from docs/ and remove it from the TOC index."""
    safe_name = Path(doc_id).name
    target_path = docs_dir / safe_name
    if not target_path.exists():
        raise HTTPException(status_code=404, detail="Document not found.")

    target_path.unlink()
    doc_store.reload()
    return {"message": f"Deleted {safe_name}"}

@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """Chat endpoint invoking the LangGraph TOC Agent."""
    messages = []
    for item in request.history:
        role = item.get("role")
        content = item.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role in ["assistant", "agent"]:
            messages.append(AIMessage(content=content))

    messages.append(HumanMessage(content=request.message))

    resolved_section_id = request.section_id
    if request.doc_id and not resolved_section_id and request.page:
        
        for doc in doc_store.get_catalog():
            if doc["doc_id"] == request.doc_id:
                for sec in doc.get("outline", []):
                    if request.page in sec.get("pages", []):
                        resolved_section_id = sec["section_id"]
                        break

    final_state = agent_app.invoke({
        "messages": messages,
        "doc_id": request.doc_id,
        "section_id": resolved_section_id,
        "page": request.page,
        "selected_text": request.selected_text,
    })

    last_msg = final_state["messages"][-1]
    reply_text = last_msg.content if hasattr(last_msg, "content") else str(last_msg)

    sections_consulted = []
    for msg in final_state["messages"]:
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            for tc in msg.tool_calls:
                if tc.get("name") == "fetch_section_chunk":
                    args = tc.get("args", {})
                    sections_consulted.append(
                        SectionRef(
                            doc_id=args.get("doc_id", ""),
                            section_id=args.get("section_id", ""),
                        )
                    )

    relevant_outlines = doc_store.find_relevant_outlines(request.message)

    return ChatResponse(
        reply=reply_text,
        sections_consulted=sections_consulted,
        relevant_outlines=[d["doc_id"] for d in relevant_outlines],
    )