from datetime import date
from sqlalchemy import func
from app.models import Usage

def check_quota(db, tenant_id, user_id, limit: int) -> bool:
    """True = allowed, False = over limit"""
    used = (
        db.query(func.coalesce(func.sum(Usage.queries_used), 0))
        .filter(Usage.tenant_id == tenant_id,
                Usage.user_id == user_id,
                Usage.day == date.today())
        .scalar()
    )
    return used < limit


def record_usage(db, tenant_id, user_id, tokens: int = 0):
    """Increment today's diary row (create if missing)."""
    row = (db.query(Usage)
             .filter(Usage.tenant_id == tenant_id,
                     Usage.user_id == user_id,
                     Usage.day == date.today())
             .first())
    if not row:
        row = Usage(tenant_id=tenant_id, user_id=user_id,
                    day=date.today(), queries_used=0, tokens_used=0)
        db.add(row)
    row.queries_used += 1
    row.tokens_used += tokens
    db.commit()