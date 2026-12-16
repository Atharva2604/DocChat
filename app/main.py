from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
import os

from app.auth import router as auth_router, get_current_tenant
from app.models import Tenant
from app.routes_document import router as docs_router
from app.routes_chat import router as chat_router
from app.routes_ws import router as ws_router

app = FastAPI(title="DocChat API")

# Comma-separated list, or "*" for a single-origin deployment (no cookies used,
# so "*" is safe — credentials are never sent).
_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=_origins != ["*"],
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


# ── serve the built React app (single-origin production deploy) ────────────
# Registered LAST so every API/docs route above wins the match first.
import os as _os
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_STATIC_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "static")

if _os.path.isdir(_STATIC_DIR):
    _assets = _os.path.join(_STATIC_DIR, "assets")
    if _os.path.isdir(_assets):
        app.mount("/assets", StaticFiles(directory=_assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        """Serve a real file if it exists, otherwise the SPA shell (client routing)."""
        if full_path:
            candidate = _os.path.realpath(_os.path.join(_STATIC_DIR, full_path))
            # guard against ../ path traversal escaping the static dir
            if candidate.startswith(_os.path.realpath(_STATIC_DIR) + _os.sep) and _os.path.isfile(candidate):
                return FileResponse(candidate)
        return FileResponse(_os.path.join(_STATIC_DIR, "index.html"))