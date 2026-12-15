"""
Password hashing + JWT.

Deliberately stdlib-only (hashlib.pbkdf2_hmac) plus PyJWT — no bcrypt/
passlib dependency tree. The stored format is self-describing:

    pbkdf2_sha256$<salt>$<hexdigest>
"""
import hashlib
import hmac
import os
import secrets
import time

import jwt
from dotenv import load_dotenv

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "docchat-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
JWT_TTL_SECONDS = 60 * 60 * 24 * 7          # 7 days

PBKDF2_ITERATIONS = 100_000


# ── passwords ───────────────────────────────────────────────────────────────
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, expected = stored.split("$")
    except (ValueError, AttributeError):
        return False
    if scheme != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    )
    # constant-time compare — never leak how close the guess was
    return hmac.compare_digest(digest.hex(), expected)


# ── tokens ──────────────────────────────────────────────────────────────────
def create_access_token(user_id: str, tenant_id: str, email: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,          # subject = user id
        "tenant": tenant_id,     # carried so one decode gives full context
        "email": email,
        "iat": now,
        "exp": now + JWT_TTL_SECONDS,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Raises jwt.PyJWTError on tampered/expired tokens."""
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
