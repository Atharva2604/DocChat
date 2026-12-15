import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, Chats, Messages
from app.auth import get_current_tenant
from app.retrieval import retrieve
from app.reranker import rerank
from app.llm import generate_answer
from app.catalog import build_catalog
from app.quota import check_quota, record_usage

router = APIRouter()


class QueryIn(BaseModel):
    query: str
    chat_id: str | None = None          # null → start a new chat


def _get_chat(db, chat_id: str, tenant_id: str) -> Chats:
    chat = db.get(Chats, chat_id)
    if not chat or chat.tenant_id != tenant_id:      # isolation: 404, not 403
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat


@router.post("/chat/query")
def chat_query(
    payload: QueryIn,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    if not check_quota(db, tenant.id, None, limit=100):
        raise HTTPException(status_code=429, detail="Daily query limit reached (100/day)")

    # ── resolve chat (reuse or create) ───────────────────────────────
    if payload.chat_id:
        chat = _get_chat(db, payload.chat_id, tenant.id)
    else:
        chat = Chats(tenant_id=tenant.id, title=payload.query[:60])
        db.add(chat)
        db.commit()
        db.refresh(chat)

    # ── answer ───────────────────────────────────────────────────────
    catalog = build_catalog(db, tenant.id)
    hits = retrieve(db, tenant.id, payload.query, top_k=20)
    top = rerank(payload.query, hits, top_k=5) if hits else []
    result = generate_answer(payload.query, top, catalog=catalog)

    answer = (result.get("answer") or "").strip()
    source = result.get("source", "context")

    if source == "catalog" or not top:
        citations = []
        if not answer or "not found" in answer.lower():
            answer = "Could not verify answer — try rephrasing."
    else:
        valid = [c for c in result.get("citations", [])
                 if isinstance(c, int) and 1 <= c <= len(top)]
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
    record_usage(db, tenant.id, None, tokens=0)
    db.commit()

    return {
        "chat_id": str(chat.id),
        "answer": answer,
        "citations": citations,
        "source": source,
    }


@router.get("/chats")
def list_chats(
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    chats = (
        db.query(Chats)
        .filter(Chats.tenant_id == tenant.id)
        .order_by(Chats.created_at.desc())
        .all()
    )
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
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    chat = _get_chat(db, chat_id, tenant.id)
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
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    chat = _get_chat(db, chat_id, tenant.id)
    db.delete(chat)                 # ON DELETE CASCADE → messages go too
    db.commit()
    return {"deleted": chat_id}