import os
import hashlib

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, Documents
from app.auth import get_current_tenant

from arq import create_pool
from arq.connections import RedisSettings

router = APIRouter()

MAX_FILES_PER_UPLOAD = 5        # files in ONE request
MAX_DOCS_PER_TENANT = 100       # total files per tenant
MAX_SIZE = 10 * 1024 * 1024     # 10 mb per file
ALLOWED_EXT = {"pdf", "docx", "txt"}

# Same DSN the worker uses — localhost on your machine, rediss:// on Upstash.
REDIS_DSN = os.getenv("REDIS_URL", "redis://localhost:6379/0")

_pool = None


async def get_pool():
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(REDIS_DSN))   # reused
    return _pool


@router.post("/documents")
async def upload_files(
    files: list[UploadFile] = File(...),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    # ── 1. batch size ────────────────────────────────────────────────
    if not 1 <= len(files) <= MAX_FILES_PER_UPLOAD:
        raise HTTPException(
            status_code=400,
            detail=f"Upload 1 to {MAX_FILES_PER_UPLOAD} files at once (got {len(files)})",
        )

    # ── 2. read once + validate every file BEFORE touching disk ──────
    payloads = []                                  # (filename, ext, bytes)
    for f in files:
        name = f.filename or "unnamed"
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in ALLOWED_EXT:
            raise HTTPException(status_code=415, detail=f"Unsupported file type: {name}")

        data = await f.read()
        if len(data) > MAX_SIZE:
            raise HTTPException(status_code=413, detail=f"File too large: {name}")
        if len(data) == 0:
            raise HTTPException(status_code=400, detail=f"Empty file: {name}")

        payloads.append((name, ext, data))

    # ── 3. total document cap (failed uploads don't consume slots) ──
    used = (
        db.query(Documents)
        .filter(
            Documents.tenant_id == tenant.id,
            Documents.status != "failed",
        )
        .count()
    )
    free = MAX_DOCS_PER_TENANT - used
    if free <= 0:
        raise HTTPException(
            status_code=429,
            detail=f"Document limit reached ({MAX_DOCS_PER_TENANT} files)",
        )
    if len(payloads) > free:
        raise HTTPException(
            status_code=429,
            detail=f"Only {free} of {MAX_DOCS_PER_TENANT} slots left — remove some files first",
        )

    # ── 4. process each file ─────────────────────────────────────────
    pool = await get_pool()
    results = []
    uploaded = 0
    duplicates = 0

    for name, ext, data in payloads:
        sha = hashlib.sha256(data).hexdigest()

        # duplicate → WARN, don't re-upload
        dup = (
            db.query(Documents)
            .filter(Documents.tenant_id == tenant.id, Documents.sha256 == sha)
            .first()
        )
        if dup and dup.status != "failed":
            duplicates += 1
            results.append({
                "file_name": name,
                "document_id": str(dup.id),
                "status": dup.status,
                "warning": f"Duplicate content — already uploaded as '{dup.file_name}'",
            })
            continue

        if dup:                      # failed duplicate → retry instead of blocking
            dup.status = "pending"
            dup.error = None
            db.commit()
            await pool.enqueue_job("process_document", str(dup.id))
            uploaded += 1
            results.append({
                "file_name": name,
                "document_id": str(dup.id),
                "status": dup.status,
                "warning": "Retrying previous failed upload",
            })
            continue

        os.makedirs("uploads", exist_ok=True)
        file_path = os.path.join("uploads", f"{sha}.{ext}")
        with open(file_path, "wb") as fh:
            fh.write(data)

        doc = Documents(
            tenant_id=tenant.id,
            file_name=name,
            file_path=file_path,
            sha256=sha,
            size_bytes=len(data),
            status="pending",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        await pool.enqueue_job("process_document", str(doc.id))

        uploaded += 1
        results.append({
            "file_name": name,
            "document_id": str(doc.id),
            "status": doc.status,
            "warning": None,
        })

    return {
        "results": results,
        "uploaded": uploaded,
        "duplicates": duplicates,
        "remaining_slots": MAX_DOCS_PER_TENANT - used - uploaded,
    }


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
            "error": d.error,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in docs
    ]


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Documents)
        .filter(
            Documents.id == document_id,
            Documents.tenant_id == tenant.id,        # isolation: not yours → 404
        )
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = doc.file_path

    db.delete(doc)          # PG ON DELETE CASCADE → chunks go too
    db.commit()

    # only remove the file if no other doc shares the same bytes
    if file_path and os.path.exists(file_path):
        still_used = db.query(Documents).filter(Documents.file_path == file_path).first()
        if not still_used:
            os.remove(file_path)

    return {"deleted": document_id}