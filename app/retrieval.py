from sqlalchemy import text
from sentence_transformers import SentenceTransformer

embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")

def retrieve(db, tenant_id: str, query: str, top_k: int = 20) -> list[dict]:
    query_vec = embedder.encode(query, normalize_embeddings=True).tolist()

    rows = db.execute(
        text("""
            SELECT id, document_id, chunk_index, text, page_no,
                   1 - (embedding <=> CAST(:vec AS vector)) AS score
            FROM chunks
            WHERE tenant_id = :tenant_id
            ORDER BY embedding <=> CAST(:vec AS vector)
            LIMIT :k
        """),
        {"vec": str(query_vec), "tenant_id": tenant_id, "k": top_k},
    ).mappings().all()

    return [dict(r) for r in rows]