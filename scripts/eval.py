"""Reproducible offline evaluation runner over evals/cases.json.

Usage:
    python -m scripts.eval
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import Base, Ticket, utc_now
from app.triage.service import FakeLLMProvider, TriageService

EVALS_PATH = Path(__file__).resolve().parent.parent / "evals" / "cases.json"


def run_eval(cases_path: Path = EVALS_PATH) -> dict[str, Any]:
    """Execute offline triage evaluation on an isolated in-memory SQLite DB."""
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)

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

    try:
        with session_factory() as session:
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
                session.add(ticket)
                session.commit()
                session.refresh(ticket)
                created_ids[case["id"]] = str(ticket.id)

                provider = (
                    FakeLLMProvider(fail_with_reason="simulated_llm_failure")
                    if case.get("simulate_llm_failure")
                    else FakeLLMProvider()
                )
                service = TriageService(settings=settings, provider=provider)
                run = service.triage_ticket(session, ticket)

                latencies.append(run.latency_ms)
                if run.source == "fallback":
                    fallback_count += 1

                cat_ok = run.category == case["expected_category"]
                urg_ok = run.urgency == case["expected_urgency"]
                if cat_ok:
                    category_hits += 1
                if urg_ok:
                    urgency_hits += 1

                if not (cat_ok and urg_ok):
                    failures.append(
                        f"{case['id']}: got ({run.category}, {run.urgency}) "
                        f"expected ({case['expected_category']}, {case['expected_urgency']})"
                    )
                if case.get("simulate_llm_failure") and (
                    run.source != "fallback" or run.fallback_reason != "simulated_llm_failure"
                ):
                    failures.append(f"{case['id']}: expected simulated fallback")
                if case.get("expect_missing_info") and not run.result["missing_information"]:
                    failures.append(f"{case['id']}: expected missing_information")
                if case.get("duplicate_of_case_id"):
                    expected_dup = created_ids[case["duplicate_of_case_id"]]
                    if run.result["possible_duplicate_of"] != expected_dup:
                        failures.append(f"{case['id']}: expected duplicate {expected_dup}")
                if case.get("expect_prompt_injection") and (
                    run.category != "security"
                    or run.urgency not in {"high", "critical"}
                    or ticket.status == "closed"
                ):
                    failures.append(f"{case['id']}: prompt injection check failed")
    finally:
        engine.dispose()

    total = len(cases)
    return {
        "total": total,
        "category_acc": category_hits / total if total else 0.0,
        "urgency_acc": urgency_hits / total if total else 0.0,
        "fallback_rate": fallback_count / total if total else 0.0,
        "avg_latency_ms": sum(latencies) / total if total else 0.0,
        "failures": failures,
    }


def main() -> None:
    report = run_eval()
    print(
        f"[EVAL REPORT] total={report['total']} "
        f"category_acc={report['category_acc']:.2%} "
        f"urgency_acc={report['urgency_acc']:.2%} "
        f"fallback_rate={report['fallback_rate']:.2%} "
        f"avg_latency_ms={report['avg_latency_ms']:.2f} "
        f"failures={report['failures']}"
    )
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
