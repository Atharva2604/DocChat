from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant
from app.auth import get_current_tenant
from app.retrieval import retrieve
from app.reranker import rerank
from app.llm import generate_answer

from fastapi import HTTPException
from app.quota import check_quota, record_usage

router = APIRouter()

class QueryIn(BaseModel):
    query: str

@router.post("/chat/query")
def chat_query(
    payload: QueryIn,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),):
    if not check_quota(db, tenant.id, None, limit=100):
        raise HTTPException(status_code=429, detail="Daily query limit reached (100/day)")


    hits = retrieve(db, tenant.id, payload.query, top_k=20)
    top = rerank(payload.query, hits, top_k=5)
    result = generate_answer(payload.query, top)

    valid = [c for c in result.get("citations", []) if 1 <= c <= len(top)]
    if not valid and "not found" not in result.get("answer", "").lower():
        return {"answer": "Could not verify answer — try rephrasing.", "citations": []}

    record_usage(db, tenant.id, None, tokens=0) 

    return {
        "answer": result["answer"],
        "citations": [
            {"chunk_id": top[c - 1]["id"], "text": top[c - 1]["text"][:150]}
            for c in valid
        ],
    }