from __future__ import annotations

from scripts.eval import run_eval


def test_evals_20_cases_offline_report() -> None:
    report = run_eval()
    assert report["total"] == 20
    assert report["failures"] == [], f"Eval failures: {report['failures']}"

    print(
        f"\n[EVAL REPORT] total={report['total']} "
        f"category_acc={report['category_acc']:.2%} "
        f"urgency_acc={report['urgency_acc']:.2%} "
        f"fallback_rate={report['fallback_rate']:.2%} "
        f"avg_latency_ms={report['avg_latency_ms']:.2f} "
        f"failures={report['failures']}"
    )

    assert report["category_acc"] >= 0.90, f"Low category accuracy: {report['failures']}"
    assert report["urgency_acc"] >= 0.85, f"Low urgency accuracy: {report['failures']}"
    assert report["fallback_rate"] > 0.0
