"""messages cascade on chat delete

Revision ID: CASCADE2
Revises: CASCADE1
Create Date: 2026-12-15
"""
from alembic import op

revision = "CASCADE2"
down_revision = "CASCADE1"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_chat_id_fkey")
    op.execute(
        "ALTER TABLE messages ADD CONSTRAINT messages_chat_id_fkey "
        "FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE"
    )


def downgrade():
    op.execute("ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_chat_id_fkey")
    op.execute(
        "ALTER TABLE messages ADD CONSTRAINT messages_chat_id_fkey "
        "FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE NO ACTION"
    )