"""Drop redundant uq_tickets_external_id constraint on PostgreSQL.

Revision ID: 0002_drop_dup_ext_id
Revises: 0001_initial
Create Date: 2026-12-21
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_drop_dup_ext_id"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("uq_tickets_external_id", "tickets", type_="unique")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_unique_constraint("uq_tickets_external_id", "tickets", ["external_id"])
