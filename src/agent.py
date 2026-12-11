"""LangGraph Agent for Document Research.
- Receives relevant outlines (TOC) dynamically from doc_store.
- Agent calls `fetch_section_chunk` tool to fetch specific section chunks on demand.
- Loops deterministically and returns a mentor-style answer.
"""
import json
from typing import Annotated, Any, Dict, Optional, Sequence
from typing_extensions import TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, OPENROUTER_MODEL
from doc_store import doc_store

_current_doc_id: Optional[str] = None
_current_section_id: Optional[str] = None


@tool
def fetch_section_chunk(doc_id: str, section_id: str) -> str:
    """
    Fetch the full text and extracted tables for a specific section from a document.
    - doc_id: Name of file (e.g. 'HEC-UG-Education-Policy-2023.pdf')
    - section_id: Section identifier from the TOC (e.g. 'sec_3', 'sec_4')
    """
    if _current_doc_id and doc_id != _current_doc_id:
        print(f"[AGENT][BLOCKED] Tried fetching '{doc_id}' ({section_id}), locked to '{_current_doc_id}'")
        return (
            f"[Error: Only document '{_current_doc_id}' is active. "
            f"Do not call fetch_section_chunk for '{doc_id}'.]"
        )

    if _current_section_id and section_id != _current_section_id:
        print(
            f"[AGENT][NOTE] UI selected section '{_current_section_id}', "
            f"agent fetched '{section_id}' in '{doc_id}'"
        )
        return (
            f"[Error: The user locked section '{_current_section_id}' in '{_current_doc_id}'. "
            f"Call fetch_section_chunk with section_id='{_current_section_id}'.]"
        )

    print(f"[AGENT][TOOL] Fetching chunk -> doc_id='{doc_id}', section_id='{section_id}'")
    data = doc_store.get_section(doc_id, section_id)
    if not data:
        print(f"[AGENT][TOOL][MISS] Section '{section_id}' not found in '{doc_id}'")
        return f"[Error: Section '{section_id}' not found in document '{doc_id}']"

    content = data.get("content", "")
    print(f"[AGENT][TOOL][OK] Loaded '{data.get('title', section_id)}' ({len(content)} chars)")
    return f"--- DOCUMENT: {doc_id} | SECTION: {data.get('title', section_id)} ---\n{content}"


tools = [fetch_section_chunk]
tool_node = ToolNode(tools)


class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    doc_id: Optional[str]
    section_id: Optional[str]
    page: Optional[int]
    selected_text: Optional[str]


def get_llm():
    if not OPENROUTER_API_KEY:
        print("⚠️ Warning: OPENROUTER_API_KEY is not set in .env.")

    return ChatOpenAI(
        base_url=OPENROUTER_BASE_URL,
        api_key=OPENROUTER_API_KEY,
        model=OPENROUTER_MODEL,
        temperature=0.2,
        default_headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "HTTP-Referer": "http://localhost:8000",
            "X-Title": "TOC Research Agent",
        },
    ).bind_tools(tools)


def agent_reasoner(state: AgentState) -> Dict[str, Any]:
    global _current_doc_id

    user_query = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_query = str(msg.content)
            break

    active_doc = state.get("doc_id")
    active_sec = state.get("section_id")
    active_page = state.get("page")
    selected_text = (state.get("selected_text") or "").strip()

    _current_doc_id = active_doc
    _current_section_id = active_sec

    relevant_outlines = doc_store.find_relevant_outlines(user_query, doc_id=active_doc)
    outline_counts = {d["doc_id"]: len(d.get("outline", [])) for d in relevant_outlines}

    print(
        f"\n[AGENT][REASONER] query={user_query!r} | "
        f"locked_doc={active_doc or 'ALL'} | section={active_sec} | page={active_page} | "
        f"has_selection={bool(selected_text)}"
    )
    print(f"[AGENT][OUTLINES] Matched sections per doc: {outline_counts}")

    extra_context = ""
    if active_doc:
        extra_context += (
            "\n=== STRICT DOCUMENT LOCK ===\n"
            f"The user has selected ONLY '{active_doc}' "
            f"(section_id='{active_sec or 'any'}', page={active_page or 'any'}).\n"
            f"- ONLY call `fetch_section_chunk` with doc_id='{active_doc}'. "
            f"NEVER fetch chunks from any other document.\n"
        )
        if active_page:
            extra_context += (
                f"- Pay special attention to page {active_page} when answering and citing.\n"
            )
        extra_context += (
            f"- If the answer is not found in '{active_doc}', state clearly that ")
    else:
        extra_context += (
            "\n=== ALL DOCUMENTS MODE ===\n"
            "No single document is locked. You may search outlines across all provided "
            "documents and call `fetch_section_chunk` on matching section(s).\n"
        )

    if selected_text:
        extra_context += (
            f'\n=== USER HIGHLIGHTED TEXT ===\n"""\n{selected_text}\n"""\n'
            "Prioritize answering or explaining based on this highlighted text.\n"
        )

    system_prompt = (
        "You are an objective, precise Document Research Assistant.\n"
        "Your job is to answer the user's question directly and accurately using ONLY "
        "the retrieved document sections or provided highlighted text.\n\n"
        "=== AVAILABLE DOCUMENT OUTLINES (TABLE OF CONTENTS) ===\n"
        f"{json.dumps(relevant_outlines, indent=2)}\n"
        "=======================================================\n"
        f"{extra_context}\n"
        "RULES:\n"
        "1. Check the user's question against the document outlines above.\n"
        "2. Identify the relevant doc_id and section_id, then call `fetch_section_chunk(doc_id, section_id)`.\n"
        "3. If a single document is locked, use ONLY that document and state clearly if the answer is not in it.\n"
        "4. Answer the question directly in a clear, formal research style—do NOT ask follow-up "
        "questions like 'Would you like me to fetch...'.\n"
        "5. Cite the exact document name, section title, and page numbers.\n"
        "6. If the answer is not in the retrieved text, state that clearly.\n"
        "7. Never mention internal system terms such as 'outlines', 'table of contents', "
        "'section_id', 'doc_id', or tool names in your reply—answer naturally using only the document content.\n"
    )

    messages = list(state["messages"])
    if not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=system_prompt)] + messages
    else:
        messages[0] = SystemMessage(content=system_prompt)

    try:
        llm = get_llm()
        response = llm.invoke(messages)
        tool_calls = getattr(response, "tool_calls", None) or []
        if tool_calls:
            calls_fmt = [(tc.get("name"), tc.get("args")) for tc in tool_calls]
            print(f"[AGENT][LLM] Requested tool calls: {calls_fmt}")
        else:
            print(f"[AGENT][LLM] Returned final answer ({len(str(response.content))} chars)")
        return {"messages": [response]}
    except Exception as e:
        import traceback
        print(f"\n[ERROR in agent_reasoner]: {e}")
        traceback.print_exc()
        return {
            "messages": [
                AIMessage(
                    content=f"[Agent Note: Model call status: '{e}'. "
                            f"To get live LLM answers, configure OPENAI_API_KEY in your .env file. "
                            f"The backend matched relevant outlines for: "
                            f"{[d['doc_id'] for d in relevant_outlines]}]"
                )
            ]
        }


def should_continue(state: AgentState):
    last = state["messages"][-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        return "tools"
    return END


# Graph Construction
workflow = StateGraph(AgentState)
workflow.add_node("agent", agent_reasoner)
workflow.add_node("tools", tool_node)
workflow.set_entry_point("agent")
workflow.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
workflow.add_edge("tools", "agent")

agent_app = workflow.compile()