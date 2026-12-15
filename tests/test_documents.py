"""Upload, validation, limits, duplicates, listing and deletion."""
import pytest

from app.models import Documents
from tests.conftest import file_part, headers


def upload(client, key, parts):
    return client.post("/documents", headers=headers(key), files=parts)


# ── happy path ──────────────────────────────────────────────────────────────
def test_upload_single_file(client, api_key, fake_pool):
    r = upload(client, api_key, [file_part("a.txt", b"hello world")])

    assert r.status_code == 200
    body = r.json()
    assert body["uploaded"] == 1
    assert body["duplicates"] == 0
    assert body["remaining_slots"] == 99
    assert body["results"][0]["warning"] is None
    assert body["results"][0]["status"] == "pending"

    # a worker job must have been queued
    assert fake_pool.jobs[0][0] == "process_document"


def test_upload_five_files_at_once(client, api_key, fake_pool):
    parts = [file_part(f"f{i}.txt", f"content {i}".encode()) for i in range(5)]
    r = upload(client, api_key, parts)

    assert r.status_code == 200
    assert r.json()["uploaded"] == 5
    assert len(fake_pool.jobs) == 5


def test_upload_persists_rows(client, api_key, fake_pool, db):
    upload(client, api_key, [file_part("a.txt", b"persist me")])
    assert db.query(Documents).count() == 1


# ── validation ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["malware.exe", "noext", "image.png"])
def test_wrong_extension_is_415(client, api_key, fake_pool, name):
    r = upload(client, api_key, [file_part(name, b"data")])
    assert r.status_code == 415
    assert name in r.json()["detail"]


def test_oversized_file_is_413(client, api_key, fake_pool):
    big = b"x" * (10 * 1024 * 1024 + 1)
    r = upload(client, api_key, [file_part("big.txt", big)])
    assert r.status_code == 413


def test_empty_file_is_400(client, api_key, fake_pool):
    r = upload(client, api_key, [file_part("empty.txt", b"")])
    assert r.status_code == 400


def test_six_files_is_400(client, api_key, fake_pool):
    parts = [file_part(f"f{i}.txt", f"c{i}".encode()) for i in range(6)]
    r = upload(client, api_key, parts)
    assert r.status_code == 400
    assert "1 to 5" in r.json()["detail"]


def test_missing_files_is_422(client, api_key):
    r = client.post("/documents", headers=headers(api_key))
    assert r.status_code == 422


def test_one_bad_file_rejects_the_whole_batch(client, api_key, fake_pool):
    parts = [file_part("good.txt", b"ok"), file_part("bad.exe", b"nope")]
    r = upload(client, api_key, parts)
    assert r.status_code == 415
    assert fake_pool.jobs == []          # nothing partially processed


# ── duplicates ──────────────────────────────────────────────────────────────
def test_same_content_warns_and_does_not_reupload(client, api_key, fake_pool, db):
    first = upload(client, api_key, [file_part("resume.pdf", b"same bytes", "application/pdf")])
    assert first.json()["uploaded"] == 1

    second = upload(client, api_key, [file_part("resume copy.pdf", b"same bytes", "application/pdf")])
    body = second.json()

    assert second.status_code == 200
    assert body["uploaded"] == 0
    assert body["duplicates"] == 1
    assert "Duplicate content" in body["results"][0]["warning"]
    assert "resume.pdf" in body["results"][0]["warning"]

    # still exactly one row and one queued job
    assert db.query(Documents).count() == 1
    assert len(fake_pool.jobs) == 1


def test_duplicate_inside_same_batch_is_detected(client, api_key, fake_pool, db):
    parts = [file_part("a.txt", b"twin"), file_part("b.txt", b"twin")]
    body = upload(client, api_key, parts).json()

    assert body["uploaded"] == 1
    assert body["duplicates"] == 1
    assert db.query(Documents).count() == 1


# ── 100 document cap ────────────────────────────────────────────────────────
def _seed(db, tenant_id, n, prefix="seed"):
    for i in range(n):
        db.add(Documents(
            tenant_id=tenant_id,
            file_name=f"{prefix}{i}.txt",
            file_path=f"uploads/{prefix}{i}.txt",
            sha256=f"{prefix}-{i}",
            size_bytes=10,
            status="ready",
        ))
    db.commit()


def test_hundred_documents_is_429(client, api_key, fake_pool, db):
    from app.models import Tenant
    tenant = db.query(Tenant).first()
    _seed(db, tenant.id, 100)

    r = upload(client, api_key, [file_part("one-more.txt", b"new")])
    assert r.status_code == 429
    assert "limit reached" in r.json()["detail"]


def test_batch_larger_than_remaining_slots_is_429(client, api_key, fake_pool, db):
    from app.models import Tenant
    tenant = db.query(Tenant).first()
    _seed(db, tenant.id, 98)

    parts = [file_part(f"f{i}.txt", f"new{i}".encode()) for i in range(5)]
    r = upload(client, api_key, parts)
    assert r.status_code == 429
    assert "2 of 100 slots left" in r.json()["detail"]


# ── listing ─────────────────────────────────────────────────────────────────
def test_list_returns_only_my_documents(client, api_key, fake_pool, db):
    from tests.conftest import signup
    other_key = signup(client, "other-co")

    upload(client, api_key, [file_part("mine.txt", b"mine")])
    upload(client, other_key, [file_part("theirs.txt", b"theirs")])

    r = client.get("/documents", headers=headers(api_key))
    assert r.status_code == 200
    names = [d["file_name"] for d in r.json()]
    assert names == ["mine.txt"]


# ── deletion ────────────────────────────────────────────────────────────────
def test_delete_removes_the_row(client, api_key, fake_pool, db):
    doc_id = upload(client, api_key, [file_part("gone.txt", b"bye")]).json()["results"][0]["document_id"]

    r = client.delete(f"/documents/{doc_id}", headers=headers(api_key))
    assert r.status_code == 200
    assert r.json()["deleted"] == doc_id
    assert db.query(Documents).count() == 0


def test_delete_unknown_document_is_404(client, api_key):
    r = client.delete("/documents/not-a-real-id", headers=headers(api_key))
    assert r.status_code == 404


def test_delete_someone_elses_document_is_404(client, api_key, fake_pool):
    from tests.conftest import signup
    other_key = signup(client, "other-co")

    doc_id = upload(client, other_key, [file_part("secret.txt", b"shh")]).json()["results"][0]["document_id"]

    r = client.delete(f"/documents/{doc_id}", headers=headers(api_key))
    assert r.status_code == 404          # not 403 — never leak existence
