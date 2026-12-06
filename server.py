"""FastAPI backend server for CodeLore AI Graph RAG Workspace."""

import os
from pathlib import Path
from typing import Any, Optional
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import (
    BASE_DIR,
    DEFAULT_PROVIDER,
    GEMINI_MODEL,
    GRAPH_PERSIST_PATH,
    MAX_GRAPH_HOPS,
    MAX_RETRIES,
    OPENAI_MODEL,
    TARGET_REPO_PATH,
)
from orchestrator import CodeLoreOrchestrator
from services.chat_service import ChatService
from services.graph_service import GraphService
from services.rag_service import RAGService
from services.session_service import SessionService

app = FastAPI(
    title="CodeLore AI — Graph RAG API",
    description="Browser-based Graph RAG Code Intelligence and Repository Knowledge Graph Workspace",
    version="1.0.0",
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static file serving ──────────────────────────────────────────────────────
# Mount /static/ so that future CSS/JS/image assets can be extracted from
# index.html without rebuilding anything else. The directory is created on
# startup so the mount never fails even when the folder is empty.
_STATIC_DIR = BASE_DIR / "interface" / "web" / "static"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

# ── Service Singletons ────────────────────────────────────────────────────────
session_service = SessionService()
orchestrator = CodeLoreOrchestrator()
graph_service = GraphService(GRAPH_PERSIST_PATH, orchestrator=orchestrator)
rag_service = RAGService(orchestrator=orchestrator, graph_service=graph_service)
chat_service = ChatService(
    session_service=session_service,
    rag_service=rag_service,
    graph_service=graph_service,
)


# ================= REQUEST / RESPONSE SCHEMAS =================
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Question or prompt regarding repository history")
    session_id: Optional[str] = Field(None, description="Active conversation session ID")
    repository_id: Optional[str] = Field(None, description="Optional target repository identifier")
    selected_node: Optional[dict[str, Any]] = Field(None, description="Currently selected graph node context")
    conversation_context: Optional[list[dict[str, str]]] = Field(None, description="Optional custom conversation context")


class ChatResponse(BaseModel):
    session_id: str
    user_message: dict[str, Any]
    message: dict[str, Any]
    graph_actions: list[dict[str, Any]]
    citations: list[str]
    evidence: list[dict[str, Any]]
    is_grounded: bool
    is_fallback: bool
    iteration_logs: list[dict[str, Any]]


# ================= UTILITY ENDPOINTS =================
@app.get("/health")
def health_check():
    """Health check endpoint."""
    return {"status": "ok", "app": "CodeLore AI"}


@app.get("/api/status")
def api_status():
    """Returns server readiness, graph statistics, and active session count."""
    try:
        counts = graph_service.get_counts()
    except Exception:
        counts = {}
    active_model = GEMINI_MODEL if DEFAULT_PROVIDER == "gemini" else OPENAI_MODEL
    return {
        "status": "ready",
        "repo": TARGET_REPO_PATH.name,
        "repo_path": str(TARGET_REPO_PATH),
        "provider": DEFAULT_PROVIDER,
        "model": active_model,
        "max_retries": MAX_RETRIES,
        "max_graph_hops": MAX_GRAPH_HOPS,
        "graph": counts,
        "active_sessions": len(session_service.list_sessions()),
    }


# ================= CHAT ENDPOINTS =================
@app.post("/api/chat", response_model=ChatResponse)
def post_chat(req: ChatRequest):
    """Executes a synchronous Graph RAG question-answering turn."""
    if not req.message.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty")

    try:
        result = chat_service.send_message(
            message=req.message,
            session_id=req.session_id,
            selected_node=req.selected_node,
        )
        return result
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Graph RAG processing error: {str(err)}",
        )


@app.post("/api/chat/stream")
def post_chat_stream(req: ChatRequest):
    """Executes Graph RAG question-answering and streams the response via Server-Sent Events (SSE)."""
    if not req.message.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty")

    def event_generator():
        try:
            for sse_chunk in chat_service.send_message_stream(
                message=req.message,
                session_id=req.session_id,
                selected_node=req.selected_node,
            ):
                yield sse_chunk
        except Exception as err:
            import json
            err_payload = json.dumps({"type": "error", "message": str(err)})
            yield f"data: {err_payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ================= SESSION ENDPOINTS =================
@app.get("/api/chat/sessions")
def get_sessions():
    """Returns all active conversation sessions."""
    return session_service.list_sessions()


@app.get("/api/chat/sessions/{session_id}")
def get_session(session_id: str):
    """Returns conversation history and metadata for a specific session."""
    session = session_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Session '{session_id}' not found")
    return session.to_dict()


@app.delete("/api/chat/sessions/{session_id}")
def delete_session(session_id: str):
    """Deletes a conversation session."""
    success = session_service.delete_session(session_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Session '{session_id}' could not be deleted")
    return {"status": "deleted", "session_id": session_id}


# ================= GRAPH ENDPOINTS =================
@app.get("/api/graph")
def get_graph():
    """Returns knowledge graph topology, nodes, edges, counts, and chronological timeline commits."""
    try:
        return graph_service.get_full_graph_data()
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to load graph data: {str(err)}",
        )


@app.get("/api/graph/node/{node_id}")
def get_graph_node(node_id: str):
    """Returns comprehensive metadata, incoming/outgoing edges, and neighbors for a node."""
    node = graph_service.get_node(node_id)
    if not node:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Node '{node_id}' not found in graph")
    return node


@app.get("/api/hotspots")
def get_hotspots():
    """Returns top revised code hotspots and suggested starter questions."""
    try:
        return graph_service.get_suggested_hotspots(top_n=8)
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to find hotspots: {str(err)}",
        )


# ================= FRONTEND WORKSPACE ROUTE =================
@app.get("/", response_class=HTMLResponse)
def get_app():
    """Serves the unified browser-based Graph RAG split-screen workspace."""
    html_path = BASE_DIR / "interface" / "web" / "index.html"
    if html_path.exists():
        with open(html_path, "r", encoding="utf-8") as f:
            return f.read()

    return "<h1>CodeLore AI Workspace Initializing...</h1>"


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
