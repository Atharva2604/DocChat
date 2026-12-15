from sqlalchemy import func

from app.models import Documents, Chunks


def build_catalog(db, tenant_id: str) -> str:
    """Metadata about the tenant's files — NOT their content."""
    docs = (
        db.query(Documents)
        .filter(Documents.tenant_id == tenant_id)
        .order_by(Documents.created_at.asc())
        .all()
    )
    if not docs:
        return "TOTAL_DOCUMENTS: 0\n(no files uploaded yet)"

    chunk_counts = dict(
        db.query(Chunks.document_id, func.count(Chunks.id))
        .filter(Chunks.tenant_id == tenant_id)
        .group_by(Chunks.document_id)
        .all()
    )

    lines = []
    for i, d in enumerate(docs, 1):
        ext = (d.file_name.rsplit(".", 1)[-1].upper() if "." in d.file_name else "?")
        mb = d.size_bytes / (1024 * 1024)
        uploaded = d.created_at.strftime("%Y-%m-%d") if d.created_at else "?"
        lines.append(
            f"{i}. {d.file_name} | type={ext} | size={mb:.2f} MB | "
            f"status={d.status} | indexed_chunks={chunk_counts.get(d.id, 0)} | uploaded={uploaded}"
        )

    return (
        "DOCUMENT CATALOG (metadata only — this is NOT document content):\n"
        + "\n".join(lines)
        + f"\nTOTAL_DOCUMENTS: {len(docs)}"
    )