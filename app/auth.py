"""
Authentication.

Two credentials, two scopes:

    X-API-Key: dc_live_...   → TENANT scope (machine / integration)
    Authorization: Bearer …  → USER   scope (a person, owns their chats)

Every protected route asks for `get_auth_context`; `get_current_tenant` is kept
as a thin wrapper so routes that only care about the tenant don't change.
"""
from typing import NamedTuple

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, User
from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

import hashlib
import secrets


class AuthContext(NamedTuple):
    tenant: Tenant
    user: User | None          # None when authenticated with an API key only


# ── request bodies ──────────────────────────────────────────────────────────
class SignUpIn(BaseModel):
    name: str


class RegisterIn(BaseModel):
    tenant_name: str
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


router = APIRouter()


# ── dependencies (defined before the routes that use them) ──────────────────
def get_auth_context(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> AuthContext:
    # 1) JWT wins when both are sent
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Invalid authorization header")
        try:
            payload = decode_access_token(token)
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid or expired token")

        user = db.get(User, payload.get("sub", ""))
        tenant = db.get(Tenant, payload.get("tenant", ""))
        # both must still exist AND still belong together
        if not user or not tenant or user.tenant_id != tenant.id:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        return AuthContext(tenant=tenant, user=user)

    # 2) API key → tenant only
    if x_api_key:
        key_hash = hashlib.sha256(x_api_key.encode()).hexdigest()
        tenant = db.query(Tenant).filter(Tenant.key_hash == key_hash).first()
        if not tenant:
            raise HTTPException(status_code=401, detail="Invalid API key")
        return AuthContext(tenant=tenant, user=None)

    raise HTTPException(
        status_code=401,
        detail="Missing credentials — send Authorization: Bearer <token> or X-API-Key",
    )


def get_current_tenant(ctx: AuthContext = Depends(get_auth_context)) -> Tenant:
    """Backwards-compatible guard: existing routes keep working unchanged."""
    return ctx.tenant


# ── endpoints ───────────────────────────────────────────────────────────────
@router.post("/auth/signup")            # legacy: tenant + key only, no user
def signup(payload: SignUpIn, db: Session = Depends(get_db)):
    api_key = "dc_live_" + secrets.token_hex(32)
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    tenant = Tenant(name=payload.name, key_hash=key_hash)
    db.add(tenant)
    db.commit()

    return {"api_key": api_key}


@router.post("/auth/register")
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if "@" not in payload.email:
        raise HTTPException(status_code=400, detail="Invalid email address")

    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    api_key = "dc_live_" + secrets.token_hex(32)
    tenant = Tenant(
        name=payload.tenant_name,
        key_hash=hashlib.sha256(api_key.encode()).hexdigest(),
    )
    db.add(tenant)
    db.flush()                              # need tenant.id before the user

    user = User(
        tenant_id=tenant.id,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, tenant.id, user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "api_key": api_key,                 # shown ONCE, never recoverable
        "tenant": tenant.name,
        "email": user.email,
    }


@router.post("/auth/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()

    # one generic message for BOTH wrong email and wrong password —
    # otherwise the response tells an attacker which emails exist
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token(user.id, tenant.id, user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "tenant": tenant.name,
        "email": user.email,
    }


@router.get("/auth/me")
def me(ctx: AuthContext = Depends(get_auth_context)):
    return {
        "user_id": ctx.user.id if ctx.user else None,
        "email": ctx.user.email if ctx.user else None,
        "tenant": ctx.tenant.name,
        "tenant_id": ctx.tenant.id,
        "auth_method": "jwt" if ctx.user else "api_key",
    }
