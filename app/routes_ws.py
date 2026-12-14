from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import asyncio
import os
import hashlib

import redis.asyncio as redis

from app.db import SessionLocal
from app.models import Tenant, Documents

router = APIRouter()

redis_client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))


def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


@router.websocket("/ws/documents/{document_id}")
async def job_progress(websocket: WebSocket, document_id: str):
    await websocket.accept()

    # AUTH: key from query param (browsers can't set WS headers)
    api_key = websocket.query_params.get("api_key")
    if not api_key:
        await websocket.close(code=4401)
        return

    db = SessionLocal()
    try:
        tenant = db.query(Tenant).filter(Tenant.key_hash == _hash_key(api_key)).first()
        if not tenant:
            await websocket.close(code=4401)
            return

        doc = db.get(Documents, document_id)
        if not doc:
            await websocket.close(code=4404)
            return
        if doc.tenant_id != tenant.id:
            await websocket.close(code=4403)
            return

        # race fix: job already finished before client connected
        if doc.status in ("ready", "failed"):
            await websocket.send_text(doc.status)
            await websocket.close()
            return
    finally:
        db.close()

    # SUBSCRIBE to worker's channel
    pubsub = redis_client.pubsub()
    channel = f"job:{document_id}"

    try:
        await pubsub.subscribe(channel)

        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message is None:
                await asyncio.sleep(0.1)
                continue

            data = message["data"]
            if isinstance(data, bytes):
                data = data.decode("utf-8")

            await websocket.send_text(data)

            if data == "ready" or data.startswith("failed"):
                await websocket.close()
                break

    except WebSocketDisconnect:
        print(f"Client disconnected: {document_id}")
    except Exception as e:
        print(f"WS error: {e}")          # ← shows in uvicorn terminal
        try:
            await websocket.close(code=4500)
        except Exception:
            pass
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()