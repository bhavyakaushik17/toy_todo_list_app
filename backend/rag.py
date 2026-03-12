"""
RAG: dummy email ingestion (chunk, embed, vector store) and retrieval.
Vector store: Pinecone. Embeddings via OpenAI; similarity search via Pinecone.
"""

import json
import os
from contextlib import nullcontext
from pathlib import Path

from openai import OpenAI

from data.dummy_emails import get_dummy_emails

# Pinecone index for email chunks (dense vectors from OpenAI text-embedding-3-small)
PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "toy-app-rag")
PINECONE_NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "emails")
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSION = 1536

CHUNK_SIZE = 400
CHUNK_OVERLAP = 50


def _get_pinecone_index():
    """Return a Pinecone Index instance. Requires PINECONE_API_KEY."""
    api_key = os.environ.get("PINECONE_API_KEY")
    if not api_key:
        raise ValueError("PINECONE_API_KEY not set")
    from pinecone import Pinecone

    pc = Pinecone(api_key=api_key)
    return pc.Index(name=PINECONE_INDEX_NAME)


def _chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks of roughly `size` characters."""
    if not text or not text.strip():
        return []
    chunks = []
    start = 0
    text = text.strip()
    while start < len(text):
        end = start + size
        if end < len(text):
            break_at = text.rfind("\n", start, end + 1)
            if break_at == -1:
                break_at = text.rfind(". ", start, end + 1)
            if break_at != -1:
                end = break_at + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap if overlap < end - start else end
    return chunks


def _embed(texts: list[str]) -> list[list[float]]:
    """Get OpenAI embeddings for a list of texts."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not set")
    client = OpenAI()
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [e.embedding for e in resp.data]


def _build_chunks_from_emails() -> list[tuple[str, str, dict]]:
    """Turn dummy emails into (id, text, metadata) chunks."""
    emails = get_dummy_emails()
    out = []
    for email in emails:
        full_text = f"Subject: {email['subject']}\n\n{email['body']}"
        chunks = _chunk_text(full_text)
        for i, chunk in enumerate(chunks):
            chunk_id = f"{email['id']}_chunk_{i}"
            meta = {"email_id": email["id"], "subject": email["subject"], "from": email["from"]}
            out.append((chunk_id, chunk, meta))
    return out


def ensure_vector_store() -> None:
    """
    If the Pinecone index namespace is empty, ingest dummy emails (chunk, embed, upsert).
    Idempotent: safe to call on every startup. Requires PINECONE_API_KEY and OPENAI_API_KEY.
    The index must already exist (create it in the Pinecone console: dimension 1536, metric cosine).
    """
    api_key = os.environ.get("PINECONE_API_KEY")
    if not api_key:
        return
    try:
        index = _get_pinecone_index()
    except Exception:
        return
    # Check if namespace already has vectors (describe_index_stats)
    try:
        stats = index.describe_index_stats()
        ns = stats.namespaces.get(PINECONE_NAMESPACE)
        if ns is not None and ns.vector_count and ns.vector_count > 0:
            return  # already populated
    except Exception:
        pass

    chunks = _build_chunks_from_emails()
    if not chunks:
        return

    texts = [c[1] for c in chunks]
    try:
        embeddings = _embed(texts)
    except Exception:
        return

    vectors = []
    for (chunk_id, text, meta), emb in zip(chunks, embeddings):
        # Pinecone metadata: string, number, boolean, or list of strings
        vectors.append(
            (
                chunk_id,
                emb,
                {
                    "text": text,
                    "email_id": meta["email_id"],
                    "subject": meta["subject"],
                    "from": meta["from"],
                },
            )
        )
    try:
        index.upsert(
            vectors=vectors,
            namespace=PINECONE_NAMESPACE,
            show_progress=False,
        )
    except Exception:
        pass


def retrieve(query: str, top_k: int = 5) -> list[dict]:
    """
    Semantic search over email chunks in Pinecone. Returns list of dicts with keys:
    text, email_id, subject, from, distance (lower = more similar). Uses cosine; distance = 1 - score.
    """
    try:
        from observability import get_tracer
        tracer = get_tracer()
    except Exception:
        tracer = None
    span_cm = tracer.start_as_current_span("rag.retrieve") if tracer else nullcontext()
    with span_cm:
        if tracer:
            from opentelemetry import trace
            span = trace.get_current_span()
            if span.is_recording():
                span.set_attribute("rag.query", (query or "")[:200])
                span.set_attribute("rag.top_k", top_k)
        if not os.environ.get("PINECONE_API_KEY"):
            return []
        try:
            index = _get_pinecone_index()
        except Exception:
            return []
        try:
            query_emb = _embed([query])[0]
        except Exception:
            return []

        try:
            response = index.query(
                vector=query_emb,
                top_k=min(top_k, 100),
                namespace=PINECONE_NAMESPACE,
                include_metadata=True,
                include_values=False,
            )
        except Exception:
            return []

        out = []
        for match in (response.matches or []):
            meta = getattr(match, "metadata", None) or {}
            # score is cosine similarity (higher = more similar); we expose distance = 1 - score
            score = getattr(match, "score", None)
            distance = 1.0 - float(score) if score is not None else 0.0
            out.append({
                "text": meta.get("text", ""),
                "email_id": meta.get("email_id", ""),
                "subject": meta.get("subject", ""),
                "from": meta.get("from", ""),
                "distance": distance,
            })
        return out


def extract_action_items_from_chunks(chunks: list[dict]) -> list[str]:
    """
    Use OpenAI to extract a list of action items from retrieved email chunks.
    """
    try:
        from observability import get_tracer
        tracer = get_tracer()
    except Exception:
        tracer = None
    span_cm = tracer.start_as_current_span("rag.extract_action_items") if tracer else nullcontext()
    with span_cm:
        if tracer:
            from opentelemetry import trace
            span = trace.get_current_span()
            if span.is_recording():
                span.set_attribute("rag.chunk_count", len(chunks))
        if not chunks:
            return []

        if not os.environ.get("OPENAI_API_KEY"):
            return ["(Set OPENAI_API_KEY to extract action items.)"]

        combined = "\n\n---\n\n".join(
            f"[{c.get('subject', '')}] {c.get('text', c)}" for c in chunks
        )
        client = OpenAI()
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "You extract action items from email content. Return only a JSON array of strings, one action item per element. No other text.",
                },
                {
                    "role": "user",
                    "content": f"Extract all action items (tasks, to-dos, follow-ups, things someone must do) from this email content:\n\n{combined}",
                },
            ],
        )
        text = (response.choices[0].message.content or "").strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            items = json.loads(text)
            return [str(x).strip() for x in items if x]
        except json.JSONDecodeError:
            return [
                line.strip()
                for line in text.split("\n")
                if line.strip()
                and line.strip()[0:1] in "-*•123456789"
            ]


def get_action_items_from_emails(query: str = "", top_k: int = 5) -> str:
    """
    End-to-end RAG: retrieve email chunks with the given query, then extract action items via LLM.
    Returns a single string suitable for the agent to show the user (list of action items or error message).
    """
    if not query or not query.strip():
        query = "action items tasks to do follow up deadlines"
    chunks = retrieve(query=query.strip(), top_k=top_k)
    if not chunks:
        return "No relevant email content found. The email store may be empty or the query didn't match any chunks. (Pinecone index may need PINECONE_API_KEY and a run of ensure_vector_store.)"
    items = extract_action_items_from_chunks(chunks)
    if not items:
        return "No action items could be extracted from the retrieved emails."
    lines = [f"{i+1}. {item}" for i, item in enumerate(items)]
    return "Action items from emails:\n" + "\n".join(lines)
