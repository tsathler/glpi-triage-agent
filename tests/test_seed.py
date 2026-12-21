from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Ticket
from scripts.seed import SEED_TICKETS, seed_tickets


def test_seed_tickets_is_idempotent(db_session: Session) -> None:
    expected_count = len(SEED_TICKETS)
    assert expected_count == 8

    inserted_1, skipped_1 = seed_tickets(db_session)
    assert (inserted_1, skipped_1) == (expected_count, 0)
    assert db_session.scalar(select(func.count(Ticket.id))) == expected_count

    inserted_2, skipped_2 = seed_tickets(db_session)
    assert (inserted_2, skipped_2) == (0, expected_count)
    assert db_session.scalar(select(func.count(Ticket.id))) == expected_count
