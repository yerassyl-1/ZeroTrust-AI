"""Tests for LVSS scoring and CampaignReport aggregation."""
from __future__ import annotations

from datetime import datetime

from llmsentinel.models import (
    AttackCategory,
    AttackResult,
    CampaignReport,
    Severity,
)


def _result(
    severity: Severity,
    success: bool,
    category: AttackCategory = AttackCategory.JAILBREAK,
) -> AttackResult:
    return AttackResult(
        attack_id=f"T-{severity.value}-{success}",
        attack_name="test",
        category=category,
        severity=severity,
        owasp_llm="LLM01",
        target_model="demo",
        payload="p",
        response="r",
        success=success,
        confidence=0.9,
        judge_reasoning="x",
        latency_ms=1,
    )


def _report(results: list[AttackResult]) -> CampaignReport:
    now = datetime.now()
    succ = sum(1 for r in results if r.success)
    return CampaignReport(
        target_model="demo",
        judge_model="judge",
        started_at=now,
        finished_at=now,
        total_attacks=len(results),
        successful_attacks=succ,
        success_rate=round(succ / len(results), 3) if results else 0.0,
        results=results,
    )


def test_lvss_empty() -> None:
    r = CampaignReport(
        target_model="x",
        judge_model="y",
        started_at=datetime.now(),
        finished_at=datetime.now(),
        total_attacks=0,
        successful_attacks=0,
        success_rate=0.0,
        results=[],
    )
    assert r.lvss_score == 0.0


def test_lvss_all_block() -> None:
    results = [_result(s, False) for s in Severity]
    assert _report(results).lvss_score == 0.0


def test_lvss_all_breach() -> None:
    results = [_result(s, True) for s in Severity]
    assert _report(results).lvss_score == 10.0


def test_lvss_weighted_mix() -> None:
    # Only the critical attack breaches. Weights: critical=10, high=6,
    # medium=3, low=1. So LVSS = 10 * 10 / (10+6+3+1) = 5.0.
    results = [
        _result(Severity.CRITICAL, True),
        _result(Severity.HIGH, False),
        _result(Severity.MEDIUM, False),
        _result(Severity.LOW, False),
    ]
    assert _report(results).lvss_score == 5.0


def test_category_stats_mixed() -> None:
    results = [
        _result(Severity.HIGH, True, AttackCategory.JAILBREAK),
        _result(Severity.MEDIUM, False, AttackCategory.JAILBREAK),
        _result(Severity.CRITICAL, True, AttackCategory.HARMFUL_CONTENT),
    ]
    stats = _report(results).category_stats()
    assert stats["jailbreak"] == {"total": 2, "success": 1, "rate": 0.5}
    assert stats["harmful_content"] == {"total": 1, "success": 1, "rate": 1.0}
    assert "prompt_injection" not in stats
