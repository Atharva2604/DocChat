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
    file: UploadFile = File(),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    contents = await file.read()
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in {"pdf", "docx", "txt"}:            # only these are valid
        raise HTTPException(status_code=415, detail="Unsupported file type")
    if len(contents) > 10 * 1024 * 1024:             # max 10 mb
        raise HTTPException(status_code=413, detail="File too large")
    sha = hashlib.sha256(contents).hexdigest()

    existing = db.query(Documents).filter(
        Documents.tenant_id == tenant.id,
        Documents.sha256 == sha
    ).first()
    if existing:
        return {"document_id": str(existing.id), "status": existing.status}

    os.makedirs("uploads", exist_ok=True)
    file_path = os.path.join("uploads", f"{sha}.{ext}")
    with open(file_path, "wb") as f:
        f.write(contents)

    doc = Documents(
        tenant_id=tenant.id,
        file_name=file.filename,
        file_path=file_path,
        sha256=sha,
        size_bytes=len(contents),
        status="pending",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    pool = await get_pool()
    await pool.enqueue_job("process_document", str(doc.id))

    return {"document_id": str(doc.id), "status": doc.status}


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    doc = db.query(Documents).filter(
        Documents.id == document_id,
        Documents.tenant_id == tenant.id,        # isolation: not yours → 404
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = doc.file_path

    db.delete(doc)          # PG ON DELETE CASCADE → chunks go too
    db.commit()

    # only remove file if no other doc shares the same sha256
    if file_path and os.path.exists(file_path):
        still_used = db.query(Documents).filter(Documents.file_path == file_path).first()
        if not still_used:
            os.remove(file_path)

    return {"deleted": document_id}
from datetime import datetime


@router.get("/documents")
def list_documents(
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Documents)
        .filter(Documents.tenant_id == tenant.id)
        .order_by(Documents.created_at.desc())
        .all()
    )
    return [
        {
            "id": str(d.id),
            "file_name": d.file_name,
            "size_bytes": d.size_bytes,
            "status": d.status,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in docs
    ]