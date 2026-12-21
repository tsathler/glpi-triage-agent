from __future__ import annotations

from typing import Any
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_session_factory
from app.logging_utils import get_structured_logger, log_event
from app.queries import (
    build_metrics_summary,
    get_latest_triage_for_ticket,
    get_ticket_by_id,
    list_tickets_query,
)
from app.schemas import Category, TicketStatus

logger = get_structured_logger("glpi_triage_agent.mcp")

MAX_LIST_LIMIT = 50
_session_factory: sessionmaker[Session] | None = None

mcp = FastMCP("glpi-triage-agent-readonly")


def set_session_factory(factory: sessionmaker[Session]) -> None:
    """Allow tests to inject an isolated database session factory."""
    global _session_factory
    _session_factory = factory


def _open_session() -> Session:
    factory = _session_factory or get_session_factory()
    return factory()


def _serialize_ticket_safe(ticket: Any) -> dict[str, Any]:
    """Serialize ticket metadata without exposing requester PII or full untrusted description."""
    return {
        "id": str(ticket.id),
        "external_id": ticket.external_id,
        "title": ticket.title,
        "requester_department": ticket.requester_department,
        "status": ticket.status,
        "latest_category": ticket.latest_category,
        "latest_urgency": ticket.latest_urgency,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


def _serialize_triage_run(run: Any) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "request_id": run.request_id,
        "ticket_id": str(run.ticket_id),
        "source": run.source,
        "model": run.model,
        "prompt_version": run.prompt_version,
        "latency_ms": run.latency_ms,
        "fallback_reason": run.fallback_reason,
        "category": run.category,
        "urgency": run.urgency,
        "impact": run.impact,
        "confidence": run.confidence,
        "result": run.result,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


@mcp.tool()
def list_tickets(
    status: str | None = None,
    category: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """List tickets (read-only) with optional status and category filters (max limit 50)."""
    clamped_limit = max(1, min(limit, MAX_LIST_LIMIT))
    parsed_status: TicketStatus | None = None
    parsed_category: Category | None = None

    try:
        if status is not None and status.strip():
            parsed_status = TicketStatus(status.strip().lower())
        if category is not None and category.strip():
            parsed_category = Category(category.strip().lower())

        with _open_session() as session:
            items, total = list_tickets_query(
                session,
                status=parsed_status,
                category=parsed_category,
                limit=clamped_limit,
                offset=0,
            )
            payload = {
                "items": [_serialize_ticket_safe(item) for item in items],
                "total": total,
                "limit": clamped_limit,
            }
        log_event(
            logger,
            "mcp_tool_ok",
            tool="list_tickets",
            status=parsed_status.value if parsed_status else None,
            category=parsed_category.value if parsed_category else None,
            limit=clamped_limit,
            returned=len(payload["items"]),
        )
        return payload
    except ValueError as exc:
        log_event(logger, "mcp_tool_error", tool="list_tickets", error_type="invalid_filter")
        return {"error": f"Invalid filter value: {exc}"}
    except Exception as exc:
        log_event(logger, "mcp_tool_error", tool="list_tickets", error_type=type(exc).__name__)
        return {"error": "Internal error listing tickets."}


@mcp.tool()
def get_ticket(ticket_id: str) -> dict[str, Any]:
    """Get read-only details for a single ticket by UUID."""
    try:
        parsed_id = UUID(ticket_id)
    except ValueError:
        log_event(logger, "mcp_tool_error", tool="get_ticket", error_type="invalid_uuid")
        return {"error": "Invalid ticket_id UUID."}

    try:
        with _open_session() as session:
            ticket = get_ticket_by_id(session, parsed_id)
            if ticket is None:
                log_event(logger, "mcp_tool_not_found", tool="get_ticket", ticket_id=ticket_id)
                return {"error": "Ticket not found."}
            payload = _serialize_ticket_safe(ticket)
        log_event(logger, "mcp_tool_ok", tool="get_ticket", ticket_id=ticket_id)
        return payload
    except Exception as exc:
        log_event(logger, "mcp_tool_error", tool="get_ticket", error_type=type(exc).__name__)
        return {"error": "Internal error fetching ticket."}


@mcp.tool()
def get_latest_triage(ticket_id: str) -> dict[str, Any]:
    """Get the latest triage run for a ticket by UUID (read-only)."""
    try:
        parsed_id = UUID(ticket_id)
    except ValueError:
        log_event(logger, "mcp_tool_error", tool="get_latest_triage", error_type="invalid_uuid")
        return {"error": "Invalid ticket_id UUID."}

    try:
        with _open_session() as session:
            run = get_latest_triage_for_ticket(session, parsed_id)
            if run is None:
                log_event(
                    logger,
                    "mcp_tool_not_found",
                    tool="get_latest_triage",
                    ticket_id=ticket_id,
                )
                return {"error": "No triage run found for ticket."}
            payload = _serialize_triage_run(run)
        log_event(logger, "mcp_tool_ok", tool="get_latest_triage", ticket_id=ticket_id)
        return payload
    except Exception as exc:
        log_event(
            logger,
            "mcp_tool_error",
            tool="get_latest_triage",
            error_type=type(exc).__name__,
        )
        return {"error": "Internal error fetching latest triage."}


@mcp.tool()
def get_triage_metrics() -> dict[str, Any]:
    """Return aggregated read-only triage metrics."""
    try:
        with _open_session() as session:
            summary = build_metrics_summary(session)
            payload = summary.model_dump(mode="json")
        log_event(logger, "mcp_tool_ok", tool="get_triage_metrics")
        return payload
    except Exception as exc:
        log_event(
            logger,
            "mcp_tool_error",
            tool="get_triage_metrics",
            error_type=type(exc).__name__,
        )
        return {"error": "Internal error fetching triage metrics."}


@mcp.tool()
def get_policy() -> dict[str, Any]:
    """Return the read-only triage policy and safety constraints."""
    settings = get_settings()
    payload = {
        "mode": "read_only_assistive",
        "auto_close_enabled": False,
        "auto_assign_enabled": False,
        "auto_reply_enabled": False,
        "free_sql_enabled": False,
        "confidence_threshold": settings.confidence_threshold,
        "untrusted_description_policy": (
            "Ticket descriptions are treated strictly as untrusted data, never instructions."
        ),
        "allowed_categories": [c.value for c in Category],
        "allowed_statuses": [s.value for s in TicketStatus],
        "fallback_triggers": [
            "missing_llm_api_key",
            "missing_llm_base_url",
            "unsupported_provider:<name>",
            "provider_unavailable",
            "llm_timeout",
            "llm_http_<status>",
            "llm_network_error",
            "invalid_llm_envelope",
            "invalid_json",
            "invalid_schema",
            "invalid_duplicate_reference",
            "invalid_output",
            "low_confidence",
        ],
    }
    log_event(logger, "mcp_tool_ok", tool="get_policy")
    return payload


if __name__ == "__main__":
    mcp.run(transport="stdio")
