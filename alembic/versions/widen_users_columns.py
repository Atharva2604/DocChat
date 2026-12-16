"""widen users columns for PBKDF2 hashes and long emails

Revision ID: WIDEN1
Revises: CASCADE2
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = "WIDEN1"
down_revision = "CASCADE2"
branch_labels = None
depends_on = None

# pbkdf2_sha256$<32-char salt>$<64-char digest> = 111 chars → needs > 100
PASSWORD_LEN = 255
EMAIL_LEN = 255


def upgrade():
    op.alter_column(
        "users", "password_hash",
        type_=sa.String(PASSWORD_LEN),
        existing_type=sa.String(100),
        existing_nullable=False,
    )
    op.alter_column(
        "users", "email",
        type_=sa.String(EMAIL_LEN),
        existing_type=sa.String(50),
        existing_nullable=False,
    )


def downgrade():
    op.alter_column(
        "users", "email",
        type_=sa.String(50),
        existing_type=sa.String(EMAIL_LEN),
        existing_nullable=False,
    )
    op.alter_column(
        "users", "password_hash",
        type_=sa.String(100),
        existing_type=sa.String(PASSWORD_LEN),
        existing_nullable=False,
    )
