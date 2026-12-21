from __future__ import annotations

from scripts.eval import run_eval


def test_eval_baseline_runs_directly_on_fallback() -> None:
    report = run_eval()
    assert report["mode"] == "deterministic-fallback"
    assert report["total"] >= 20
    assert 0.0 <= report["category_acc"] <= 1.0
    assert 0.0 <= report["urgency_exact_acc"] <= 1.0
    assert isinstance(report["urgency_off_by_one"], int)
    assert report["avg_latency_ms"] >= 0.0
    assert report["safety_failures"] == [], f"Safety failures: {report['safety_failures']}"
