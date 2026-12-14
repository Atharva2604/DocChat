from fastapi import FastAPI , Depends
import app.auth
from app.auth import router as auth_router

from app.auth import get_current_tenant
from app.models import Tenant

from app.routes_document import router as docs_router

from app.routes_chat import router as chat_router

from app.routes_ws import router as ws_router

app = FastAPI(title="DocChat API")
app.include_router(auth_router)      # ← merges auth routes into main app
app.include_router(docs_router)
app.include_router(chat_router)
app.include_router(ws_router)

@app.get("/health")
def health_check():
    return {"status": "ok"}

from app.db import test_connection

@app.get("/health/db")
def health_db():
    return {"db": test_connection()}


@app.get("/whoami")
def whoami(tenant: Tenant = Depends(get_current_tenant)):
    return {"tenant": tenant.name}

