"""add ON DELETE CASCADE

Revision ID: CASCADE1
Revises: fddc0d91f151
Create Date: 2026-12-14
"""
from alembic import op

revision = "CASCADE1"
down_revision = "fddc0d91f151"
branch_labels = None
depends_on = None

CASCADES = [
    # (table, fk_column, ref_table, ref_column, constraint_name)
    ("chunks",   "document_id", "documents", "id", "chunks_document_id_fkey"),
    ("messages", "chat_id",     "chats",     "id", "messages_chat_id_fkey"),
]


def upgrade():
    for table, col, ref_table, ref_col, name in CASCADES:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"FOREIGN KEY ({col}) REFERENCES {ref_table}({ref_col}) ON DELETE CASCADE"
        )


def downgrade():
    for table, col, ref_table, ref_col, name in CASCADES:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"FOREIGN KEY ({col}) REFERENCES {ref_table}({ref_col}) ON DELETE NO ACTION"
        )