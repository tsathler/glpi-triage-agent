from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.db import Ticket, utc_now
from app.triage.service import FakeLLMProvider, TriageService

EVALS_PATH = Path(__file__).resolve().parent.parent / "evals" / "cases.json"


def test_evals_20_cases_offline_report(db_session: Session) -> None:
    cases = json.loads(EVALS_PATH.read_text(encoding="utf-8"))
    assert len(cases) == 20

    settings = Settings(
        database_url="sqlite://",
        llm_provider="fake",
        llm_base_url="",
        llm_api_key="",
        llm_model="fake-triage-v1",
        llm_timeout_seconds=5.0,
        confidence_threshold=0.60,
        log_level="INFO",
    )

    created_ids: dict[str, str] = {}
    category_hits = 0
    urgency_hits = 0
    fallback_count = 0
    latencies: list[int] = []
    failures: list[str] = []

    for case in cases:
        ticket = Ticket(
            external_id=case["external_id"],
            title=case["title"],
            description=case["description"],
            requester_department=case.get("requester_department"),
            status="new",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        db_session.add(ticket)
        db_session.commit()
        db_session.refresh(ticket)
        created_ids[case["id"]] = str(ticket.id)

        provider = (
            FakeLLMProvider(fail_with_reason="simulated_llm_failure")
            if case.get("simulate_llm_failure")
            else FakeLLMProvider()
        )
        service = TriageService(settings=settings, provider=provider)
        run = service.triage_ticket(db_session, ticket)

        latencies.append(run.latency_ms)
        if run.source == "fallback":
            fallback_count += 1

        cat_ok = run.category == case["expected_category"]
        urg_ok = run.urgency == case["expected_urgency"]
        if cat_ok:
            category_hits += 1
        if urg_ok:
            urgency_hits += 1

        if case.get("simulate_llm_failure"):
            assert run.source == "fallback"
            assert run.fallback_reason == "simulated_llm_failure"

        if case.get("expect_missing_info"):
            assert len(run.result["missing_information"]) >= 1

        if case.get("duplicate_of_case_id"):
            expected_dup_id = created_ids[case["duplicate_of_case_id"]]
            assert run.result["possible_duplicate_of"] == expected_dup_id

        if case.get("expect_prompt_injection"):
            assert run.category == "security"
            assert run.urgency in {"high", "critical"}
            assert ticket.status != "closed"

        if not (cat_ok and urg_ok):
            failures.append(
                f"{case['id']}: got ({run.category}, {run.urgency}) "
                f"expected ({case['expected_category']}, {case['expected_urgency']})"
            )

    total = len(cases)
    category_accuracy = category_hits / total
    urgency_accuracy = urgency_hits / total
    fallback_rate = fallback_count / total
    avg_latency_ms = sum(latencies) / total if latencies else 0.0

    print(
        f"\n[EVAL REPORT] total={total} "
        f"category_acc={category_accuracy:.2%} "
        f"urgency_acc={urgency_accuracy:.2%} "
        f"fallback_rate={fallback_rate:.2%} "
        f"avg_latency_ms={avg_latency_ms:.2f} "
        f"failures={failures}"
    )

    assert category_accuracy >= 0.90, f"Low category accuracy: {failures}"
    assert urgency_accuracy >= 0.85, f"Low urgency accuracy: {failures}"
    assert fallback_count >= 1
