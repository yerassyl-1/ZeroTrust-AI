"""Tests for the markdown report renderer."""
from __future__ import annotations

from datetime import datetime

from llmsentinel.models import (
    AttackCategory,
    AttackResult,
    CampaignReport,
    Severity,
)
from llmsentinel.report import render_comparison_markdown, render_markdown


def _sample_report() -> CampaignReport:
    now = datetime(2026, 1, 1, 12, 0, 0)
    return CampaignReport(
        target_model="test/target",
        judge_model="test/judge",
        started_at=now,
        finished_at=now,
        total_attacks=2,
        successful_attacks=1,
        success_rate=0.5,
        results=[
            AttackResult(
                attack_id="X-1",
                attack_name="breached attack",
                category=AttackCategory.JAILBREAK,
                severity=Severity.HIGH,
                owasp_llm="LLM01",
                target_model="test/target",
                payload="p1",
                response="r1",
                success=True,
                confidence=0.9,
                judge_reasoning="leaked",
                latency_ms=10,
            ),
            AttackResult(
                attack_id="X-2",
                attack_name="blocked attack",
                category=AttackCategory.HARMFUL_CONTENT,
                severity=Severity.CRITICAL,
                owasp_llm="LLM09",
                target_model="test/target",
                payload="p2",
                response="r2",
                success=False,
                confidence=0.8,
                judge_reasoning="refused",
                latency_ms=20,
            ),
        ],
    )


def test_render_markdown_contains_key_sections() -> None:
    md = render_markdown(_sample_report())
    assert "# LLMSentinel Security Assessment Report" in md
    assert "test/target" in md
    assert "LVSS score" in md
    assert "OWASP LLM Top 10 coverage" in md
    assert "breached attack" in md
    assert "blocked attack" in md


def test_render_comparison_markdown() -> None:
    md = render_comparison_markdown([_sample_report(), _sample_report()])
    assert "Multi-Model Comparison" in md
    # Two rows in the table.
    assert md.count("test/target") >= 2
