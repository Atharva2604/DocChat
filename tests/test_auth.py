"""Auth: signup issues a key, every other route validates it."""
from tests.conftest import headers, signup


def test_signup_returns_live_key(client):
    key = signup(client, "acme")
    assert key.startswith("dc_live_")
    assert len(key) > 40


def test_signup_stores_hash_not_plaintext(client, db):
    from app.models import Tenant

    key = signup(client, "acme")
    rows = db.query(Tenant).all()
    assert len(rows) == 1
    # the plaintext key must never appear in the DB
    assert key not in rows[0].key_hash


def test_two_signups_get_different_keys(client):
    k1 = signup(client, "acme")
    k2 = signup(client, "globex")
    assert k1 != k2


def test_whoami_without_key_is_rejected(client):
    r = client.get("/whoami")
    assert r.status_code == 401          # no credentials at all
    assert "Missing credentials" in r.json()["detail"]


def test_whoami_with_bad_key_is_401(client):
    r = client.get("/whoami", headers=headers("dc_live_nope"))
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid API key"


def test_whoami_with_good_key(client):
    key = signup(client, "acme")
    r = client.get("/whoami", headers=headers(key))
    assert r.status_code == 200
    assert r.json() == {"tenant": "acme"}


def test_protected_route_rejects_bad_key(client):
    r = client.get("/documents", headers=headers("garbage"))
    assert r.status_code == 401
