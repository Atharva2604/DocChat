"""Daily query quota — the 100/day hard cap."""
from datetime import date, timedelta

from app.models import Tenant, Usage
from app.quota import check_quota, record_usage


def test_new_tenant_has_quota(db):
    t = Tenant(name="acme", key_hash="h1")
    db.add(t)
    db.commit()

    assert check_quota(db, t.id, None, limit=3) is True


def test_recording_up_to_the_limit_then_blocking(db):
    t = Tenant(name="acme", key_hash="h2")
    db.add(t)
    db.commit()

    for _ in range(3):
        assert check_quota(db, t.id, None, limit=3) is True
        record_usage(db, t.id, None, tokens=10)

    assert check_quota(db, t.id, None, limit=3) is False


def test_usage_row_is_created_once_and_incremented(db):
    t = Tenant(name="acme", key_hash="h3")
    db.add(t)
    db.commit()

    record_usage(db, t.id, None, tokens=5)
    record_usage(db, t.id, None, tokens=7)

    rows = db.query(Usage).filter(Usage.tenant_id == t.id).all()
    assert len(rows) == 1                      # one diary row, not two
    assert rows[0].queries_used == 2
    assert rows[0].tokens_used == 12


def test_quota_is_per_tenant(db):
    a = Tenant(name="a", key_hash="ha")
    b = Tenant(name="b", key_hash="hb")
    db.add_all([a, b])
    db.commit()

    for _ in range(3):
        record_usage(db, a.id, None)

    assert check_quota(db, a.id, None, limit=3) is False
    assert check_quota(db, b.id, None, limit=3) is True    # unaffected


def test_quota_is_per_day(db):
    t = Tenant(name="acme", key_hash="h4")
    db.add(t)
    db.commit()

    for _ in range(3):
        record_usage(db, t.id, None)

    # a row from yesterday must not count against today
    db.add(Usage(tenant_id=t.id, user_id=None,
                 day=date.today() - timedelta(days=1), queries_used=99))
    db.commit()

    assert check_quota(db, t.id, None, limit=3) is False    # today is still used up
