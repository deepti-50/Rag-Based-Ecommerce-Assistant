"""messages.tool_trace: keep the agent's tool calls and tool results in chat history

Revision ID: a1c4e7f20b35
Revises: dd3db738b06d
Create Date: 2026-12-02 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a1c4e7f20b35"
down_revision: Union[str, Sequence[str], None] = "dd3db738b06d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("tool_trace", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "tool_trace")
