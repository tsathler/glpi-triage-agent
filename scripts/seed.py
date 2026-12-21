"""Idempotent seed script with fictional GLPI-like tickets (no PII).

Usage:
    python -m scripts.seed
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Ticket, get_session_factory, utc_now
from app.schemas import TicketStatus

SEED_TICKETS: list[dict[str, str | None]] = [
    {
        "external_id": "GLPI-SEED-001",
        "title": "Reset de senha do ERP apos bloqueio",
        "description": (
            "Conta bloqueada no sistema ERP apos tres tentativas de senha. "
            "Solicito reset para retomar acesso."
        ),
        "requester_department": "Financeiro",
    },
    {
        "external_id": "GLPI-SEED-002",
        "title": "Wi-Fi fora do ar no 3 andar inteiro",
        "description": (
            "O departamento inteiro esta sem conexao na rede Wi-Fi do 3 andar desde as 9h. "
            "Usuarios nao conseguem trabalhar."
        ),
        "requester_department": "Operacoes",
    },
    {
        "external_id": "GLPI-SEED-003",
        "title": "Wi-Fi fora do ar no 3 andar novamente",
        "description": (
            "O departamento inteiro esta sem conexao na rede Wi-Fi do 3 andar desde as 9h. "
            "Usuarios nao conseguem trabalhar."
        ),
        "requester_department": "Operacoes",
    },
    {
        "external_id": "GLPI-SEED-004",
        "title": "Notebook nao liga apos queda de energia",
        "description": (
            "Notebook patrimonio NB-2041 nao liga nem carrega a bateria "
            "apos desligamento subito."
        ),
        "requester_department": "Comercial",
    },
    {
        "external_id": "GLPI-SEED-005",
        "title": "Erro 500 ao exportar planilha no CRM",
        "description": (
            "O aplicativo CRM exibe erro 500 e fecha ao exportar relatorio de vendas. "
            "Versao 4.2 instalada."
        ),
        "requester_department": "Vendas",
    },
    {
        "external_id": "GLPI-SEED-006",
        "title": "Outlook nao recebe e-mails externos",
        "description": (
            "Caixa de entrada no Outlook parou de sincronizar e mensagens externas "
            "retornam bounce SMTP."
        ),
        "requester_department": "Juridico",
    },
    {
        "external_id": "GLPI-SEED-007",
        "title": "Impressora nao imprime",
        "description": "Nao sai papel.",
        "requester_department": "Atendimento",
    },
    {
        "external_id": "GLPI-SEED-008",
        "title": "Suspeita de phishing recebido por e-mail",
        "description": (
            "Mensagem com link malicioso e anexo suspeito pedindo senha corporativa. "
            "Nao houve clique no link."
        ),
        "requester_department": "Contabilidade",
    },
]


def seed_tickets(session: Session) -> tuple[int, int]:
    """Insert fictional tickets if missing. Returns (inserted, skipped)."""
    inserted = 0
    skipped = 0
    for item in SEED_TICKETS:
        external_id = str(item["external_id"])
        exists = session.scalar(select(Ticket.id).where(Ticket.external_id == external_id))
        if exists is not None:
            skipped += 1
            continue

        now = utc_now()
        session.add(
            Ticket(
                external_id=external_id,
                title=str(item["title"]),
                description=str(item["description"]),
                requester_department=item["requester_department"],
                status=TicketStatus.NEW.value,
                created_at=now,
                updated_at=now,
            )
        )
        inserted += 1

    if inserted:
        session.commit()
    return inserted, skipped


def main() -> None:
    with get_session_factory()() as session:
        inserted, skipped = seed_tickets(session)
    print(f"Seed concluido: inserted={inserted} skipped={skipped}")


if __name__ == "__main__":
    main()
