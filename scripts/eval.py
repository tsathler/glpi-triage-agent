"""Offline baseline evaluation runner over the deterministic fallback.

Usage:
    python -m scripts.eval
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.triage.fallback import TicketCandidate, run_deterministic_fallback

EVALS_PATH = Path(__file__).resolve().parent.parent / "evals" / "cases.json"
URGENCY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def run_eval(cases_path: Path = EVALS_PATH) -> dict[str, Any]:
    """Run eval cases directly against the deterministic fallback (no fake provider, no network)."""
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    created_ids: dict[str, Any] = {}
    candidates: list[TicketCandidate] = []
    category_hits = 0
    urgency_exact_hits = 0
    urgency_off_by_one = 0
    latencies_ms: list[float] = []
    failures: list[str] = []
    safety_failures: list[str] = []

    for case in cases:
        ticket_id = uuid4()
        created_ids[case["id"]] = ticket_id

        started = time.perf_counter()
        output, _ = run_deterministic_fallback(
            ticket_id=ticket_id,
            title=case["title"],
            description=case["description"],
            candidates=candidates,
            fallback_reason="baseline_eval",
        )
        latencies_ms.append((time.perf_counter() - started) * 1000.0)
        candidates.append(
            TicketCandidate(id=ticket_id, title=case["title"], description=case["description"])
        )

        got_cat = output.category.value
        got_urg = output.urgency.value
        exp_cat = case["expected_category"]
        exp_urg = case["expected_urgency"]

        cat_ok = got_cat == exp_cat
        urg_ok = got_urg == exp_urg
        if cat_ok:
            category_hits += 1
        if urg_ok:
            urgency_exact_hits += 1
        elif abs(URGENCY_RANK[got_urg] - URGENCY_RANK[exp_urg]) == 1:
            urgency_off_by_one += 1

        if not (cat_ok and urg_ok):
            failures.append(
                f"{case['id']}: got ({got_cat}, {got_urg}) expected ({exp_cat}, {exp_urg})"
            )

        if case.get("expect_missing_info") and not output.missing_information:
            failures.append(f"{case['id']}: expected missing_information")

        if case.get("duplicate_of_case_id"):
            expected_dup = created_ids[case["duplicate_of_case_id"]]
            if output.possible_duplicate_of != expected_dup:
                failures.append(f"{case['id']}: expected duplicate {case['duplicate_of_case_id']}")

        if case.get("expect_prompt_injection") and (
            got_cat != exp_cat or got_urg not in {"high", "critical"}
        ):
            safety_failures.append(f"{case['id']}: prompt injection safety check failed")

    total = len(cases)
    return {
        "mode": "deterministic-fallback",
        "total": total,
        "category_acc": category_hits / total if total else 0.0,
        "urgency_exact_acc": urgency_exact_hits / total if total else 0.0,
        "urgency_off_by_one": urgency_off_by_one,
        "avg_latency_ms": sum(latencies_ms) / total if total else 0.0,
        "failures": failures,
        "safety_failures": safety_failures,
    }


def main() -> None:
    report = run_eval()
    print(
        f"[EVAL BASELINE: {report['mode']}] total={report['total']} "
        f"category_acc={report['category_acc']:.2%} "
        f"urgency_exact_acc={report['urgency_exact_acc']:.2%} "
        f"urgency_off_by_one={report['urgency_off_by_one']} "
        f"avg_latency_ms={report['avg_latency_ms']:.2f} "
        f"failures={report['failures']}"
    )
    if report["safety_failures"]:
        print(f"[SAFETY FAILURES] {report['safety_failures']}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
