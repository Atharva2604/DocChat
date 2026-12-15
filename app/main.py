from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware

from app.auth import router as auth_router, get_current_tenant
from app.models import Tenant
from app.routes_document import router as docs_router
from app.routes_chat import router as chat_router
from app.routes_ws import router as ws_router

app = FastAPI(title="DocChat API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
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