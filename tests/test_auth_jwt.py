"""JWT login: registration, login, dual auth (JWT vs API key), per-user chats."""
import pytest

from app.models import Tenant, User
from app.security import create_access_token, hash_password
from tests.conftest import bearer, headers, register, signup


# ── registration ────────────────────────────────────────────────────────────
def test_register_returns_token_and_api_key(client):
    r = register(client)
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["api_key"].startswith("dc_live_")
    assert body["tenant"] == "acme"
    assert body["email"] == "owner@acme.com"


def test_register_creates_tenant_and_user(client, db):
    register(client)
    assert db.query(Tenant).count() == 1
    assert db.query(User).count() == 1


def test_password_is_not_stored_in_plaintext(client, db):
    register(client, password="SuperSecret123")
    stored = db.query(User).first().password_hash
    assert "SuperSecret123" not in stored
    assert stored.startswith("pbkdf2_sha256$")


def test_register_rejects_short_password(client):
    r = register(client, password="short")
    assert r.status_code == 400
    assert "8 characters" in r.json()["detail"]


def test_register_rejects_bad_email(client):
    r = register(client, email="not-an-email")
    assert r.status_code == 400


def test_register_rejects_duplicate_email(client):
    register(client, email="dup@acme.com")
    r = register(client, tenant="other", email="dup@acme.com")
    assert r.status_code == 409


# ── column sizing (regression: VARCHAR(100) truncated the PBKDF2 hash) ─────
def test_password_hash_fits_the_column(client, db):
    from app.models import User

    register(client, password="a-very-long-passphrase-1234567890")
    stored = db.query(User).first().password_hash

    col_len = User.__table__.c.password_hash.type.length
    assert col_len >= 255, "password_hash column too narrow for pbkdf2 output"
    assert len(stored) <= col_len


def test_long_email_fits_the_column(client, db):
    from app.models import User

    email = "very.long.subaddress.for.testing@some-long-company-domain.com"
    r = register(client, email=email)
    assert r.status_code == 200
    assert len(email) <= User.__table__.c.email.type.length


# ── login ───────────────────────────────────────────────────────────────────
def test_login_with_correct_password(client):
    register(client, email="me@acme.com", password="password123")
    r = client.post("/auth/login", json={"email": "me@acme.com", "password": "password123"})
    assert r.status_code == 200
    assert r.json()["access_token"]


def test_login_with_wrong_password(client):
    register(client, email="me@acme.com", password="password123")
    r = client.post("/auth/login", json={"email": "me@acme.com", "password": "wrongpass1"})
    assert r.status_code == 401


def test_login_with_unknown_email_gives_the_same_message(client):
    """Must not reveal which emails exist."""
    register(client, email="real@acme.com", password="password123")

    wrong_pw = client.post("/auth/login", json={"email": "real@acme.com", "password": "nope12345"})
    no_user = client.post("/auth/login", json={"email": "ghost@acme.com", "password": "nope12345"})

    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json()["detail"] == no_user.json()["detail"]


# ── /auth/me — the dual-auth proof ─────────────────────────────────────────
def test_me_with_jwt(client):
    token = register(client).json()["access_token"]
    r = client.get("/auth/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["auth_method"] == "jwt"
    assert r.json()["email"] == "owner@acme.com"


def test_me_with_api_key(client):
    key = signup(client, "acme")
    r = client.get("/auth/me", headers=headers(key))
    assert r.status_code == 200
    assert r.json()["auth_method"] == "api_key"
    assert r.json()["user_id"] is None


def test_me_without_credentials_is_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_tampered_token_is_401(client):
    token = register(client).json()["access_token"]
    r = client.get("/auth/me", headers=bearer(token + "x"))
    assert r.status_code == 401


def test_me_with_wrong_scheme_is_401(client):
    token = register(client).json()["access_token"]
    r = client.get("/auth/me", headers={"Authorization": f"Basic {token}"})
    assert r.status_code == 401


def test_expired_token_is_401(client, db):
    from datetime import datetime, timedelta, timezone
    import jwt as pyjwt
    from app.security import JWT_ALGORITHM, JWT_SECRET

    user = db.query(User).first() or _make_user(db)
    payload = {
        "sub": user.id,
        "tenant": user.tenant_id,
        "email": user.email,
        "iat": int(datetime.now(timezone.utc).timestamp()) - 3600,
        "exp": int(datetime.now(timezone.utc).timestamp()) - 1800,
    }
    stale = pyjwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    assert client.get("/auth/me", headers=bearer(stale)).status_code == 401


def _make_user(db):
    t = Tenant(name="t", key_hash="some-hash")
    db.add(t)
    db.flush()
    u = User(tenant_id=t.id, email="x@y.com", password_hash=hash_password("password123"))
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


# ── JWT works on ordinary routes ───────────────────────────────────────────
def test_jwt_authenticates_document_upload(client, fake_pool):
    token = register(client).json()["access_token"]
    import io
    part = ("files", ("a.txt", io.BytesIO(b"hi"), "text/plain"))

    r = client.post("/documents", headers=bearer(token), files=[part])
    assert r.status_code == 200


def test_jwt_authenticates_whoami(client):
    token = register(client).json()["access_token"]
    r = client.get("/whoami", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["tenant"] == "acme"


# ── per-user chat ownership ─────────────────────────────────────────────────
def _second_user_in_same_tenant(client, db, token, email="colleague@acme.com"):
    tenant_id = client.get("/auth/me", headers=bearer(token)).json()["tenant_id"]
    u = User(tenant_id=tenant_id, email=email, password_hash=hash_password("password123"))
    db.add(u)
    db.commit()
    db.refresh(u)
    return create_access_token(u.id, tenant_id, u.email)


def test_logged_in_user_only_sees_their_own_chats(client, db, pipeline):
    token_a = register(client, email="a@acme.com").json()["access_token"]
    token_b = _second_user_in_same_tenant(client, db, token_a)

    client.post("/chat/query", headers=bearer(token_a), json={"query": "mine"})

    assert len(client.get("/chats", headers=bearer(token_a)).json()) == 1
    assert len(client.get("/chats", headers=bearer(token_b)).json()) == 0


def test_api_key_chats_are_not_shown_to_logged_in_users(client, pipeline):
    """API-key chats have no owner, so a logged-in user does not inherit them."""
    r = register(client)
    token, api_key = r.json()["access_token"], r.json()["api_key"]

    client.post("/chat/query", headers=headers(api_key), json={"query": "from a script"})
    client.post("/chat/query", headers=bearer(token), json={"query": "from a person"})

    assert len(client.get("/chats", headers=bearer(token)).json()) == 1     # only theirs
    assert len(client.get("/chats", headers=headers(api_key)).json()) == 2  # tenant-wide


def test_cannot_read_another_users_chat_even_in_same_tenant(client, db, pipeline):
    token_a = register(client, email="a@acme.com").json()["access_token"]
    token_b = _second_user_in_same_tenant(client, db, token_a)

    chat_id = client.post(
        "/chat/query", headers=bearer(token_a), json={"query": "secret"}
    ).json()["chat_id"]

    r = client.get(f"/chats/{chat_id}/messages", headers=bearer(token_b))
    assert r.status_code == 404
    assert client.delete(f"/chats/{chat_id}", headers=bearer(token_b)).status_code == 404


def test_chat_created_with_jwt_is_owned_by_that_user(client, db, pipeline):
    token = register(client).json()["access_token"]
    chat_id = client.post(
        "/chat/query", headers=bearer(token), json={"query": "hello"}
    ).json()["chat_id"]

    from app.models import Chats
    chat = db.get(Chats, chat_id)
    me = client.get("/auth/me", headers=bearer(token)).json()
    assert chat.user_id == me["user_id"]


def test_chat_created_with_api_key_has_no_owner(client, pipeline):
    key = signup(client, "acme")
    r = client.post("/chat/query", headers=headers(key), json={"query": "hi"})
    assert r.status_code == 200
    assert len(client.get("/chats", headers=headers(key)).json()) == 1
