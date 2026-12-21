from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import Ticket, check_database, get_db, utc_now
from app.logging_utils import get_structured_logger, log_event
from app.queries import (
    build_metrics_summary,
    get_latest_triage_for_ticket,
    get_ticket_by_id,
    list_tickets_query,
)
from app.schemas import (
    Category,
    HealthResponse,
    MetricsSummary,
    TicketCreate,
    TicketDetailRead,
    TicketListResponse,
    TicketRead,
    TicketStatus,
    TriageRunRead,
)
from app.triage.service import TriageService

logger = get_structured_logger("glpi_triage_agent.api")


def get_triage_service() -> TriageService:
    return TriageService()


app = FastAPI(
    title="glpi-triage-agent",
    version="0.1.0",
    description=(
        "API de triagem assistida de chamados de TI com fallback deterministico "
        "e camada MCP somente leitura."
    ),
)

router = APIRouter(prefix="/api/v1")


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        check_database(db)
    except SQLAlchemyError as exc:
        log_event(logger, "health_check_failed", error_type=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "database": "error"},
        ) from exc
    return HealthResponse(status="ok", database="ok")


@router.post("/tickets", response_model=TicketRead, status_code=status.HTTP_201_CREATED)
def create_ticket(payload: TicketCreate, db: Session = Depends(get_db)) -> Ticket:
    now = utc_now()
    ticket = Ticket(
        external_id=payload.external_id,
        title=payload.title,
        description=payload.description,
        requester_department=payload.requester_department,
        status=TicketStatus.NEW.value,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        log_event(logger, "ticket_create_conflict", external_id=payload.external_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ticket with external_id '{payload.external_id}' already exists.",
        ) from exc

    db.refresh(ticket)
    log_event(
        logger,
        "ticket_created",
        ticket_id=str(ticket.id),
        external_id=ticket.external_id,
        has_department=ticket.requester_department is not None,
    )
    return ticket


@router.get("/tickets/{ticket_id}", response_model=TicketDetailRead)
def get_ticket(ticket_id: UUID, db: Session = Depends(get_db)) -> TicketDetailRead:
    ticket = get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        )
    latest_run = get_latest_triage_for_ticket(db, ticket.id)
    return TicketDetailRead(
        **TicketRead.model_validate(ticket).model_dump(),
        latest_triage=TriageRunRead.model_validate(latest_run) if latest_run else None,
    )


@router.get("/tickets", response_model=TicketListResponse)
def list_tickets(
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    category: Category | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TicketListResponse:
    items, total = list_tickets_query(
        db,
        status=ticket_status,
        category=category,
        limit=limit,
        offset=offset,
    )
    return TicketListResponse(
        items=[TicketRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/tickets/{ticket_id}/triage", response_model=TriageRunRead)
def triage_ticket(
    ticket_id: UUID,
    db: Session = Depends(get_db),
    service: TriageService = Depends(get_triage_service),
) -> TriageRunRead:
    ticket = get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        )
    triage_run = service.triage_ticket(db, ticket)
    return TriageRunRead.model_validate(triage_run)


@router.get("/metrics/summary", response_model=MetricsSummary)
def metrics_summary(db: Session = Depends(get_db)) -> MetricsSummary:
    return build_metrics_summary(db)


app.include_router(router)
