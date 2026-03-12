import logging
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional
import json
import os
import sqlite3
import traceback
from contextlib import nullcontext

from agents import SQLiteSession
from agents.exceptions import (
    InputGuardrailTripwireTriggered,
    OutputGuardrailTripwireTriggered,
    ToolInputGuardrailTripwireTriggered,
    ToolOutputGuardrailTripwireTriggered,
)
from database import TodoModel, get_db, init_db
from agent import run_todo_agent, AgentTextOutput
from rag import ensure_vector_store, retrieve, extract_action_items_from_chunks
from observability import setup_tracing, get_tracer

AGENT_SESSION_DB = Path(__file__).resolve().parent / "conversations.db"

# Verbose logging: set LOG_LEVEL=DEBUG for tool calls and more (default INFO)
logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("todo_app")

app = FastAPI(title="Todo API")


@app.on_event("startup")
def on_startup():
    init_db()
    setup_tracing(app)
    try:
        ensure_vector_store()
    except Exception:
        pass  # RAG optional if OPENAI_API_KEY or PINECONE_API_KEY missing

# CORS: allow localhost and 127.0.0.1 by default; add production origins via CORS_ORIGINS (comma-separated)
_default_origins = [
    "http://localhost:3000", "http://localhost:5173", "http://localhost:5174",
    "http://127.0.0.1:3000", "http://127.0.0.1:5173", "http://127.0.0.1:5174",
]
_extra_origins = os.environ.get("CORS_ORIGINS", "")
if _extra_origins:
    _default_origins = _default_origins + [o.strip() for o in _extra_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_default_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(InputGuardrailTripwireTriggered)
def handle_input_guardrail(_request, exc: InputGuardrailTripwireTriggered):
    """User input was rejected by an input guardrail (e.g. off-topic)."""
    return JSONResponse(
        status_code=400,
        content={
            "detail": "Your message was not accepted. Please stick to tasks, todos, calendar, or email action items.",
            "code": "input_guardrail",
        },
    )


@app.exception_handler(OutputGuardrailTripwireTriggered)
def handle_output_guardrail(_request, exc: OutputGuardrailTripwireTriggered):
    """Agent output was rejected by an output guardrail (e.g. contained secrets)."""
    return JSONResponse(
        status_code=500,
        content={
            "detail": "The response was blocked for safety. Please try rephrasing.",
            "code": "output_guardrail",
        },
    )


@app.exception_handler(ToolInputGuardrailTripwireTriggered)
@app.exception_handler(ToolOutputGuardrailTripwireTriggered)
def handle_tool_guardrail(_request, exc):
    """A tool call was rejected by a tool guardrail."""
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc) or "That action was not allowed.", "code": "tool_guardrail"},
    )


@app.exception_handler(sqlite3.DatabaseError)
def handle_sqlite_corrupted(_request, exc: sqlite3.DatabaseError):
    """Session DB (conversations.db) is corrupted; return 503 with recovery hint."""
    logger.warning("Session database error: %s", exc)
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Chat session storage is temporarily unavailable. If you see 'database disk image is malformed', remove backend/conversations.db (and conversations.db-wal, conversations.db-shm if present) and retry.",
            "code": "session_db_error",
        },
    )


@app.exception_handler(Exception)
def catch_all(_request, exc):
    """Return 500 with error detail so we can see what broke."""
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc), "traceback": traceback.format_exc()},
    )


# --- Models ---
class TodoCreate(BaseModel):
    title: str
    completed: bool = False


class TodoUpdate(BaseModel):
    title: Optional[str] = None
    completed: Optional[bool] = None


class Todo(BaseModel):
    id: int
    title: str
    completed: bool


class AgentChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None


class ChatMessage(BaseModel):
    role: str  # 'user' | 'assistant'
    content: str


class AgentChatResponse(BaseModel):
    response: str
    session_id: str
    messages: list[ChatMessage]


class RagRetrieveRequest(BaseModel):
    query: str
    top_k: int = 5


class RagActionItemsResponse(BaseModel):
    action_items: list[str]
    chunks_used: int


def _todo_to_pydantic(row: TodoModel) -> Todo:
    return Todo(id=row.id, title=row.title, completed=row.completed)


# --- Endpoints ---
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/todos", response_model=list[Todo])
def list_todos(db: Session = Depends(get_db)):
    rows = db.query(TodoModel).order_by(TodoModel.id).all()
    return [_todo_to_pydantic(r) for r in rows]


@app.post("/todos", response_model=Todo)
def create_todo(data: TodoCreate, db: Session = Depends(get_db)):
    row = TodoModel(title=data.title, completed=data.completed)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _todo_to_pydantic(row)


@app.get("/todos/{todo_id}", response_model=Todo)
def get_todo(todo_id: int, db: Session = Depends(get_db)):
    row = db.get(TodoModel, todo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    return _todo_to_pydantic(row)


@app.put("/todos/{todo_id}", response_model=Todo)
def update_todo(todo_id: int, data: TodoUpdate, db: Session = Depends(get_db)):
    row = db.get(TodoModel, todo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    if data.title is not None:
        row.title = data.title
    if data.completed is not None:
        row.completed = data.completed
    db.commit()
    db.refresh(row)
    return _todo_to_pydantic(row)


@app.delete("/todos/{todo_id}", status_code=204)
def delete_todo(todo_id: int, db: Session = Depends(get_db)):
    row = db.get(TodoModel, todo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    db.delete(row)
    db.commit()


# --- Agent (natural language) ---
@app.post("/agent/chat", response_model=AgentChatResponse)
async def agent_chat(body: AgentChatRequest, db: Session = Depends(get_db)):
    """Process a natural language message and perform todo actions; returns the agent's reply and full conversation history."""
    session_id = (body.session_id or "").strip() or str(uuid4())
    logger.info("agent_chat message=%r session_id=%s", body.message[:80] + "..." if len(body.message) > 80 else body.message, session_id[:8])
    tracer = get_tracer()
    span_cm = tracer.start_as_current_span("agent.run") if tracer else nullcontext()
    with span_cm:
        if tracer:
            from opentelemetry import trace
            span = trace.get_current_span()
            if span.is_recording():
                span.set_attribute("session_id", session_id[:32])
                span.set_attribute("message_length", len(body.message))
        session = SQLiteSession(session_id, str(AGENT_SESSION_DB))
        result = await run_todo_agent(body.message.strip(), db, session=session)
        out = result.final_output
        if isinstance(out, AgentTextOutput):
            reply = out.response or "I didn't have a response for that."
        else:
            reply = out or "I didn't have a response for that."
        logger.info("agent_chat reply=%r", (reply or "")[:100])
        items = await session.get_items()
        messages = []
        for item in items:
            role = item.get("role", "user")
            if role not in ("user", "assistant"):
                continue
            raw = item.get("content")
            if isinstance(raw, str):
                content = raw
            elif isinstance(raw, list):
                parts = [p.get("text", p) if isinstance(p, dict) else str(p) for p in raw]
                content = " ".join(str(p) for p in parts if p)
            else:
                content = str(raw) if raw is not None else ""
            # Session may store assistant reply as structured output JSON; show only the text
            if role == "assistant" and content.strip().startswith("{"):
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, dict) and "response" in parsed and isinstance(parsed["response"], str):
                        content = parsed["response"]
                except (ValueError, TypeError):
                    pass
            messages.append(ChatMessage(role=role, content=content))
        return AgentChatResponse(response=reply, session_id=session_id, messages=messages)


# --- RAG (retrieval from dummy emails) ---
@app.post("/rag/retrieve")
def rag_retrieve(body: RagRetrieveRequest):
    """Semantic search over ingested email chunks. Returns matching chunks with metadata."""
    chunks = retrieve(query=body.query.strip(), top_k=min(body.top_k, 20))
    return {"chunks": chunks}


@app.post("/rag/action-items", response_model=RagActionItemsResponse)
def rag_action_items(body: RagRetrieveRequest):
    """Retrieve email chunks relevant to action items, then extract action items with LLM."""
    chunks = retrieve(
        query=body.query.strip() or "action items tasks to do follow up deadlines",
        top_k=min(body.top_k, 10),
    )
    action_items = extract_action_items_from_chunks(chunks)
    return RagActionItemsResponse(action_items=action_items, chunks_used=len(chunks))
