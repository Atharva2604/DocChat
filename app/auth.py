from fastapi import FastAPI
from pydantic import BaseModel
import secrets
import hashlib
from fastapi import APIRouter , Depends
from app.db import get_db
from app.models import Tenant
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Header, HTTPException

class SignUpIn(BaseModel):
    name : str

router = APIRouter()          

@router.post("/auth/signup")  #
def signup (payload : SignUpIn,db : Session = Depends(get_db)):
    api_key = "dc_live_" + secrets.token_hex(32)
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    tenant = Tenant(name = payload.name , key_hash = key_hash)
    db.add(tenant)
    db.commit()

    return {"api_key" : api_key}


def get_current_tenant(
    x_api_key: str = Header(..., alias="X-API-Key"),
    db: Session = Depends(get_db),
):
    key_hash = hashlib.sha256(x_api_key.encode()).hexdigest()
    tenant = db.query(Tenant).filter(Tenant.key_hash == key_hash).first()
    if not tenant:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return tenant







