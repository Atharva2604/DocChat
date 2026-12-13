from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant
from app.auth import get_current_tenant
from app.retrieval import retrieve

router = APIRouter()

class QueryIn(BaseModel):
    query: str

@router.post("/chat/query")
def chat_query(
    payload: QueryIn,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    results = retrieve(db, tenant.id, payload.query, top_k=5)
    return {"results": results}