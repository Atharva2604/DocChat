import json
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, Chats, Messages
from app.auth import AuthContext, get_auth_context
from app.retrieval import retrieve
from app.reranker import rerank
from app.llm import generate_answer
from app.catalog import build_catalog
from app.quota import check_quota, record_usage

router = APIRouter()

# Free-tier memory guard: the reranker model costs ~100 MB RAM on top of the
# search model. The Docker image sets RERANK_ENABLED=false (512 MB instances);
# set it to true if your host has RAM to spare.
RERANK_ENABLED = os.getenv("RERANK_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}


class QueryIn(BaseModel):
    query: str
    chat_id: str | None = None          # null → start a new chat


def _get_chat(db, chat_id: str, ctx: AuthContext) -> Chats:
    chat = db.get(Chats, chat_id)
    # isolation: not yours → 404, never 403 (don't leak existence)
    if not chat or chat.tenant_id != ctx.tenant.id:
        raise HTTPException(status_code=404, detail="Chat not found")
    # a logged-in user only sees their own chats, even inside the tenant
    if ctx.user and chat.user_id and chat.user_id != ctx.user.id:
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat


def _as_citation_int(c) -> int | None:
    """Groq sometimes returns citations as ints (1), sometimes as strings ("1", "[1]")."""
    if isinstance(c, bool):
        return None
    if isinstance(c, int):
        return c
    if isinstance(c, str):
        digits = "".join(ch for ch in c if ch.isdigit())
        return int(digits) if digits else None
    return None


@router.post("/chat/query")
def chat_query(
    payload: QueryIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    tenant, user = ctx.tenant, ctx.user
    user_id = user.id if user else None

    if not check_quota(db, tenant.id, user_id, limit=100):
        raise HTTPException(status_code=429, detail="Daily query limit reached (100/day)")

    # ── resolve chat (reuse or create) ───────────────────────────────
    if payload.chat_id:
        chat = _get_chat(db, payload.chat_id, ctx)
    else:
        chat = Chats(tenant_id=tenant.id, user_id=user_id, title=payload.query[:60])
        db.add(chat)
        db.commit()
        db.refresh(chat)

    # ── answer ───────────────────────────────────────────────────────
    catalog = build_catalog(db, tenant.id)
    hits = retrieve(db, tenant.id, payload.query, top_k=20)
    if not hits:
        top = []
    elif RERANK_ENABLED:
        top = rerank(payload.query, hits, top_k=5)
    else:
        top = hits[:5]        # hits arrive already fused + sorted (RRF) — skip the model
    result = generate_answer(payload.query, top, catalog=catalog)

    answer = (result.get("answer") or "").strip()
    source = result.get("source", "context")

    if source == "catalog" or not top:
        citations = []
        if not answer or "not found" in answer.lower():
            answer = "Could not verify answer — try rephrasing."
    else:
        valid = [n for n in (_as_citation_int(c) for c in result.get("citations", []))
                 if n is not None and 1 <= n <= len(top)]
        if valid:
            citations = [
                {"chunk_id": top[c - 1]["id"], "text": top[c - 1]["text"][:150]}
                for c in valid
            ]
        elif "not found" in answer.lower():
            citations = []
        else:
            answer = "Could not verify answer — try rephrasing."
            citations = []

    # ── persist both turns ───────────────────────────────────────────
    db.add(Messages(chat_id=chat.id, role="user", content=payload.query))
    db.add(Messages(
        chat_id=chat.id,
        role="assistant",
        content=answer,
        citations=json.dumps(citations),
    ))
    record_usage(db, tenant.id, user_id, tokens=0)
    db.commit()

    return {
        "chat_id": str(chat.id),
        "answer": answer,
        "citations": citations,
        "source": source,
    }


@router.get("/chats")
def list_chats(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    query = db.query(Chats).filter(Chats.tenant_id == ctx.tenant.id)
    if ctx.user:                       # JWT → only this user's conversations
        query = query.filter(Chats.user_id == ctx.user.id)

    chats = query.order_by(Chats.created_at.desc()).all()
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "message_count": (
                db.query(Messages).filter(Messages.chat_id == c.id).count()
            ),
        }
        for c in chats
    ]


@router.get("/chats/{chat_id}/messages")
def get_messages(
    chat_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    chat = _get_chat(db, chat_id, ctx)
    msgs = (
        db.query(Messages)
        .filter(Messages.chat_id == chat.id)
        .order_by(Messages.created_at.asc())
        .all()
    )
    return [
        {
            "id": str(m.id),
            "role": m.role,
            "content": m.content,
            "citations": json.loads(m.citations) if m.citations else [],
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in msgs
    ]


@router.delete("/chats/{chat_id}")
def delete_chat(
    chat_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    chat = _get_chat(db, chat_id, ctx)
    db.delete(chat)                 # ON DELETE CASCADE → messages go too
    db.commit()
    return {"deleted": chat_id}