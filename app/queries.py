from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Ticket, TriageRun
from app.schemas import Category, MetricsSummary, TicketStatus, TriageSource


def list_tickets_query(
    session: Session,
    *,
    status: TicketStatus | None = None,
    category: Category | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Ticket], int]:
    filters = []
    if status is not None:
        filters.append(Ticket.status == status.value)
    if category is not None:
        filters.append(Ticket.latest_category == category.value)

    count_stmt = select(func.count(Ticket.id))
    items_stmt = select(Ticket).order_by(Ticket.created_at.desc()).limit(limit).offset(offset)

    if filters:
        count_stmt = count_stmt.where(*filters)
        items_stmt = items_stmt.where(*filters)

    total = int(session.scalar(count_stmt) or 0)
    items = list(session.scalars(items_stmt).all())
    return items, total


def get_ticket_by_id(session: Session, ticket_id: UUID) -> Ticket | None:
    return session.get(Ticket, ticket_id)


def get_latest_triage_for_ticket(session: Session, ticket_id: UUID) -> TriageRun | None:
    stmt = (
        select(TriageRun)
        .where(TriageRun.ticket_id == ticket_id)
        .order_by(TriageRun.created_at.desc())
        .limit(1)
    )
    return session.scalar(stmt)


def build_metrics_summary(session: Session) -> MetricsSummary:
    total_tickets = int(session.scalar(select(func.count(Ticket.id))) or 0)
    run_count_raw, avg_latency_raw = session.execute(
        select(func.count(TriageRun.id), func.avg(TriageRun.latency_ms))
    ).one()
    total_triage_runs = int(run_count_raw or 0)

    by_category_rows = session.execute(
        select(TriageRun.category, func.count(TriageRun.id)).group_by(TriageRun.category)
    ).all()
    by_urgency_rows = session.execute(
        select(TriageRun.urgency, func.count(TriageRun.id)).group_by(TriageRun.urgency)
    ).all()
    by_source_rows = session.execute(
        select(TriageRun.source, func.count(TriageRun.id)).group_by(TriageRun.source)
    ).all()

    by_category = {str(k): int(v) for k, v in by_category_rows}
    by_urgency = {str(k): int(v) for k, v in by_urgency_rows}
    by_source = {str(k): int(v) for k, v in by_source_rows}

    if total_triage_runs > 0:
        avg_latency = float(avg_latency_raw or 0.0)
        fallback_count = by_source.get(TriageSource.FALLBACK.value, 0)
        fallback_rate = fallback_count / total_triage_runs
    else:
        avg_latency = 0.0
        fallback_rate = 0.0

    return MetricsSummary(
        total_tickets=total_tickets,
        total_triage_runs=total_triage_runs,
        by_category=by_category,
        by_urgency=by_urgency,
        by_source=by_source,
        average_latency_ms=round(avg_latency, 2),
        fallback_rate=round(fallback_rate, 4),
    )
