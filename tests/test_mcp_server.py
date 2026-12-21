from __future__ import annotations

import asyncio

from sqlalchemy.orm import Session

from app import mcp_server
from app.db import Ticket, utc_now
from app.triage.service import FakeLLMProvider, TriageService


def test_mcp_exposes_only_readonly_tools() -> None:
    tools = asyncio.run(mcp_server.mcp.list_tools())
    names = {tool.name for tool in tools}
    assert names == {
        "list_tickets",
        "get_ticket",
        "get_latest_triage",
        "get_triage_metrics",
        "get_policy",
    }


def test_mcp_tools_return_expected_data_without_description(db_session: Session) -> None:
    ticket = Ticket(
        external_id="GLPI-MCP-1",
        title="Impressora sem toner sala 102",
        description="Texto interno do chamado que nao precisa ser exposto via MCP.",
        requester_department="Administrativo",
        status="new",
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add(ticket)
    db_session.commit()
    db_session.refresh(ticket)

    service = TriageService(provider=FakeLLMProvider())
    service.triage_ticket(db_session, ticket)

    listed = mcp_server.list_tickets(category="printer", limit=999)
    assert listed["limit"] == 50
    assert listed["total"] == 1
    assert "description" not in listed["items"][0]

    fetched = mcp_server.get_ticket(str(ticket.id))
    assert fetched["external_id"] == "GLPI-MCP-1"
    assert "description" not in fetched

    latest = mcp_server.get_latest_triage(str(ticket.id))
    assert latest["category"] == "printer"
    assert latest["ticket_id"] == str(ticket.id)

    metrics = mcp_server.get_triage_metrics()
    assert metrics["total_tickets"] == 1
    assert metrics["total_triage_runs"] == 1

    policy = mcp_server.get_policy()
    assert policy["auto_close_enabled"] is False
    assert policy["auto_assign_enabled"] is False
    assert policy["auto_reply_enabled"] is False
    assert policy["free_sql_enabled"] is False


def test_mcp_tools_handle_invalid_inputs() -> None:
    assert "error" in mcp_server.get_ticket("not-a-uuid")
    assert "error" in mcp_server.get_latest_triage("not-a-uuid")
    assert "error" in mcp_server.list_tickets(status="invalid_status")
