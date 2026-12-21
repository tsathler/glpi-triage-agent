from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app import main as app_main


def test_healthcheck(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_healthcheck_returns_503_on_database_error(client: TestClient, monkeypatch) -> None:
    def _boom(session) -> bool:
        raise SQLAlchemyError("db down")

    monkeypatch.setattr(app_main, "check_database", _boom)
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["detail"] == {"status": "error", "database": "error"}


def test_create_get_list_ticket(client: TestClient) -> None:
    payload = {
        "external_id": "GLPI-1001",
        "title": "Reset de senha do ERP",
        "description": "Minha conta ficou bloqueada apos tres tentativas de senha no ERP.",
        "requester_department": "Financeiro",
    }
    create_resp = client.post("/api/v1/tickets", json=payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["external_id"] == "GLPI-1001"
    assert created["status"] == "new"

    ticket_id = created["id"]
    detail_resp = client.get(f"/api/v1/tickets/{ticket_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["id"] == ticket_id
    assert detail["latest_triage"] is None

    list_resp = client.get("/api/v1/tickets?limit=10&offset=0")
    assert list_resp.status_code == 200
    listing = list_resp.json()
    assert listing["total"] == 1
    assert len(listing["items"]) == 1


def test_create_duplicate_external_id_returns_409(client: TestClient) -> None:
    payload = {
        "external_id": "GLPI-DUP-1",
        "title": "Impressora sem toner",
        "description": "Impressora da sala 201 sem toner.",
    }
    first = client.post("/api/v1/tickets", json=payload)
    assert first.status_code == 201

    second = client.post("/api/v1/tickets", json=payload)
    assert second.status_code == 409


def test_create_invalid_ticket_returns_422(client: TestClient) -> None:
    # Title shorter than 5 chars
    response = client.post(
        "/api/v1/tickets",
        json={"external_id": "GLPI-BAD-1", "title": "Oi", "description": "curto"},
    )
    assert response.status_code == 422

    # Description longer than 5000 chars
    response = client.post(
        "/api/v1/tickets",
        json={
            "external_id": "GLPI-BAD-2",
            "title": "Titulo valido",
            "description": "x" * 5001,
        },
    )
    assert response.status_code == 422


def test_get_missing_ticket_returns_404(client: TestClient) -> None:
    response = client.get(f"/api/v1/tickets/{uuid4()}")
    assert response.status_code == 404


def test_triage_endpoint_persists_without_auto_closing_and_updates_metrics(
    client: TestClient,
) -> None:
    create_resp = client.post(
        "/api/v1/tickets",
        json={
            "external_id": "GLPI-TRIAGE-1",
            "title": "Suspeita de phishing no email",
            "description": "Recebi um link malicioso pedindo minha senha corporativa.",
            "requester_department": "Comercial",
        },
    )
    assert create_resp.status_code == 201
    ticket_id = create_resp.json()["id"]

    triage_resp = client.post(f"/api/v1/tickets/{ticket_id}/triage")
    assert triage_resp.status_code == 200
    triage_data = triage_resp.json()
    assert triage_data["ticket_id"] == ticket_id
    assert triage_data["category"] == "security"
    assert triage_data["source"] in {"fake", "fallback"}
    assert triage_data["result"]["category"] == "security"

    detail_resp = client.get(f"/api/v1/tickets/{ticket_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] != "closed"
    assert detail["latest_category"] == "security"
    assert detail["latest_triage"]["id"] == triage_data["id"]

    filtered_resp = client.get("/api/v1/tickets?category=security")
    assert filtered_resp.status_code == 200
    assert filtered_resp.json()["total"] == 1

    metrics_resp = client.get("/api/v1/metrics/summary")
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()
    assert metrics["total_tickets"] == 1
    assert metrics["total_triage_runs"] == 1
    assert metrics["by_category"]["security"] == 1
