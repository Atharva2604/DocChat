from sentence_transformers import SentenceTransformer
from arq.connections import RedisSettings

from app.db import SessionLocal
from app.models import Documents, Chunks
from app.parsing import parse_file
from app.chunking import chunk_text

import os
from dotenv import load_dotenv
import redis.asyncio as aioredis

load_dotenv()

# Must come from the environment: localhost only works on your machine.
# `rediss://` (Upstash, TLS) is parsed into ssl=True automatically.
REDIS_DSN = os.getenv("REDIS_URL", "redis://localhost:6379/0")


async def startup(ctx):
    ctx["embedder"] = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
    ctx["redis"] = aioredis.from_url(REDIS_DSN)


async def shutdown(ctx):
    await ctx["redis"].aclose()


async def publish(ctx, document_id, msg):
    await ctx["redis"].publish(f"job:{document_id}", msg)   # ONLY this line!


async def process_document(ctx, document_id):
    db = SessionLocal()
    try:
        doc = db.get(Documents, document_id)
        if not doc or doc.status == "ready":
            return

        doc.status = "processing"
        db.commit()
        await publish(ctx, document_id, "processing")

        try:
            await publish(ctx, document_id, "parsing")
            
            text = parse_file(doc.file_path)

            await publish(ctx, document_id, "chunking")
            pieces = chunk_text(text, size=800)

            await publish(ctx, document_id, f"embedding: 0/{len(pieces)}")
            vectors = ctx["embedder"].encode(pieces, normalize_embeddings=True).tolist()

            for i, (piece, vec) in enumerate(zip(pieces, vectors)):
                db.add(Chunks(
                    document_id=doc.id,
                    tenant_id=doc.tenant_id,
                    chunk_index=i,
                    text=piece,
                    embedding=vec,
                ))
            doc.status = "ready"
            db.commit()
            await publish(ctx, document_id, "ready")

        except Exception as e:
            db.rollback()
            doc.status = "failed"
            doc.error = str(e)[:500]
            db.commit()
            await publish(ctx, document_id, f"failed: {e}")

    finally:
        db.close()


class WorkerSettings:
    functions = [process_document]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(REDIS_DSN)
    max_tries = 3