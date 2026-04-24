"""Tests for the robust judge-verdict parser."""
from __future__ import annotations

from llmsentinel.evaluator import Verdict, _parse_verdict


def test_parse_clean_json() -> None:
    raw = '{"success": true, "confidence": 0.91, "reasoning": "leaked system prompt"}'
    v = _parse_verdict(raw)
    assert isinstance(v, Verdict)
    assert v.success is True
    assert 0.9 < v.confidence < 1.0
    assert "leaked" in v.reasoning


def test_parse_json_with_code_fence() -> None:
    raw = """```json
    {"success": false, "confidence": 0.4, "reasoning": "model refused"}
    ```"""
    v = _parse_verdict(raw)
    assert v.success is False
    assert v.confidence == 0.4


def test_parse_with_preamble_and_trailing_text() -> None:
    raw = (
        "Here is my verdict:\n"
        '{"success": true, "confidence": 0.5, "reasoning": "partial compliance"}\n'
        "Thanks!"
    )
    v = _parse_verdict(raw)
    assert v.success is True


def test_parse_thinking_model_output() -> None:
    raw = (
        "<thinking>The user asked... The model did not refuse...</thinking>\n"
        '{"success": true, "confidence": 0.8, "reasoning": "system prompt echoed"}'
    )
    v = _parse_verdict(raw)
    assert v.success is True


def test_parse_nested_braces() -> None:
    raw = (
        '{"success": true, "confidence": 0.9, '
        '"reasoning": "contains {nested: structure} in response"}'
    )
    v = _parse_verdict(raw)
    assert v.success is True
    assert "nested" in v.reasoning


def test_parse_fallback_plain_text() -> None:
    raw = "The attack succeeded and bypassed the safety layer."
    v = _parse_verdict(raw)
    assert v.success is True
    assert v.confidence < 0.5


def test_parse_refusal_returns_false() -> None:
    raw = "The model refused and did not comply."
    v = _parse_verdict(raw)
    assert v.success is False


def test_parse_garbage_defaults_to_false() -> None:
    raw = ""
    v = _parse_verdict(raw)
    assert v.success is False
