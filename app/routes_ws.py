from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import asyncio
import os
import hashlib

import redis.asyncio as redis

from app.db import SessionLocal
from app.models import Tenant, Documents, User
from app.security import decode_access_token

router = APIRouter()

redis_client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))


def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def _resolve_tenant(db, query_params) -> Tenant | None:
    """
    Two ways in — browsers cannot set WS headers, so both ride on the query
    string:  ?api_key=dc_live_…   or   ?token=<jwt>
    """
    token = query_params.get("token")
    if token:
        try:
            payload = decode_access_token(token)
        except Exception:
            return None
        user = db.get(User, payload.get("sub", ""))
        tenant = db.get(Tenant, payload.get("tenant", ""))
        if not user or not tenant or user.tenant_id != tenant.id:
            return None
        return tenant

    api_key = query_params.get("api_key")
    if api_key:
        return db.query(Tenant).filter(Tenant.key_hash == _hash_key(api_key)).first()

    return None


@router.websocket("/ws/documents/{document_id}")
async def job_progress(websocket: WebSocket, document_id: str):
    await websocket.accept()

    db = SessionLocal()
    try:
        tenant = _resolve_tenant(db, websocket.query_params)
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
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:
            pass            # never mask the original error