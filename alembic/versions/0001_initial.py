"""Initial schema for tickets and triage_runs.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-21
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

portable_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tickets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("external_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("requester_department", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="new"),
        sa.Column("latest_category", sa.String(length=32), nullable=True),
        sa.Column("latest_urgency", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("external_id", name="uq_tickets_external_id"),
    )
    op.create_index("ix_tickets_external_id", "tickets", ["external_id"], unique=True)
    op.create_index("ix_tickets_status", "tickets", ["status"], unique=False)
    op.create_index("ix_tickets_latest_category", "tickets", ["latest_category"], unique=False)

    op.create_table(
        "triage_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("ticket_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(precision=10, scale=6),
            nullable=False,
            server_default="0",
        ),
        sa.Column("fallback_reason", sa.String(length=255), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("urgency", sa.String(length=20), nullable=False),
        sa.Column("impact", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("result", portable_json, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_triage_runs_request_id", "triage_runs", ["request_id"], unique=False)
    op.create_index("ix_triage_runs_ticket_id", "triage_runs", ["ticket_id"], unique=False)
    op.create_index("ix_triage_runs_source", "triage_runs", ["source"], unique=False)
    op.create_index("ix_triage_runs_category", "triage_runs", ["category"], unique=False)
    op.create_index("ix_triage_runs_urgency", "triage_runs", ["urgency"], unique=False)
    op.create_index("ix_triage_runs_created_at", "triage_runs", ["created_at"], unique=False)
    op.create_index(
        "ix_triage_runs_ticket_created",
        "triage_runs",
        ["ticket_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_triage_runs_ticket_created", table_name="triage_runs")
    op.drop_index("ix_triage_runs_created_at", table_name="triage_runs")
    op.drop_index("ix_triage_runs_urgency", table_name="triage_runs")
    op.drop_index("ix_triage_runs_category", table_name="triage_runs")
    op.drop_index("ix_triage_runs_source", table_name="triage_runs")
    op.drop_index("ix_triage_runs_ticket_id", table_name="triage_runs")
    op.drop_index("ix_triage_runs_request_id", table_name="triage_runs")
    op.drop_table("triage_runs")

    op.drop_index("ix_tickets_latest_category", table_name="tickets")
    op.drop_index("ix_tickets_status", table_name="tickets")
    op.drop_index("ix_tickets_external_id", table_name="tickets")
    op.drop_table("tickets")
