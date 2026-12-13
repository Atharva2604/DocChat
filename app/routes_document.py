import os
import hashlib

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, Documents
from app.auth import get_current_tenant

from pathlib import Path

from arq import create_pool
from arq.connections import RedisSettings

router = APIRouter()
_pool = None

async def get_pool():
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings())   # one connection, reused
    return _pool

@router.post("/documents")
async def upload_file(
    file : UploadFile = File(),
    tenant: Tenant = Depends(get_current_tenant),
    db : Session = Depends(get_db),
    ):
    
    contents = await file.read()
    ext = file.filename.rsplit(".", 1)[-1].lower() 
    if ext not in {"pdf" , "docx","txt"}:         ## Other than these files all are invalid
        raise HTTPException(status_code = 415 , detail = "Unsupported file type")
    if len(contents) > 10 * 1024 * 1024 :         ##Not more than 10 mb is allowed
        raise HTTPException (status_code = 413 , detail = "File too large")
    sha = hashlib.sha256(contents).hexdigest()

    existing = db.query(Documents).filter(
    Documents.tenant_id == tenant.id,
    Documents.sha256 == sha
    ).first()
    if existing:
     return {"document_id": str(existing.id), "status": existing.status}

    os.makedirs("uploads" , exist_ok = True)
    file_path = os.path.join("uploads" , f"{sha}.{ext}")
    with open(file_path, "wb") as f:                            # "wb" = write bytes
        f.write(contents)

    doc = Documents(
        tenant_id=tenant.id,        # isolation: belongs to caller
        file_name=file.filename,    # original name (for display)
        file_path=file_path,        # where bytes live on disk
        sha256=sha,                 # fingerprint (dedup key)
        size_bytes=len(contents),
        status="pending",           # worker will flip this later
    )
    db.add(doc)
    db.commit()                       # ← actually writes to Postgres
    db.refresh(doc)
    pool = await get_pool()
    await pool.enqueue_job("process_document", str(doc.id))

    return {"document_id": str(doc.id), "status": doc.status}



      