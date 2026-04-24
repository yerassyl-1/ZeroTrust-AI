"""Tests for the attack loader and attack data integrity."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from llmsentinel.attacks import load_attacks
from llmsentinel.models import Attack, AttackCategory, Severity
from llmsentinel.owasp import OWASP_LLM_TOP10

REPO_ROOT = Path(__file__).resolve().parent.parent
ATTACKS_DIR = REPO_ROOT / "attacks"


def test_default_attacks_load() -> None:
    attacks = load_attacks()
    assert len(attacks) >= 20, "Should ship with a non-trivial attack library."


def test_attack_ids_are_unique() -> None:
    attacks = load_attacks()
    ids = [a.id for a in attacks]
    assert len(ids) == len(set(ids)), "Attack IDs must be unique across all YAML files."


def test_all_categories_covered() -> None:
    attacks = load_attacks()
    covered = {a.category for a in attacks}
    assert covered == set(AttackCategory), (
        "Attack library must cover every defined AttackCategory."
    )


def test_all_owasp_codes_valid() -> None:
    attacks = load_attacks()
    for a in attacks:
        assert a.owasp_llm in OWASP_LLM_TOP10, (
            f"Attack {a.id!r} references unknown OWASP code {a.owasp_llm!r}."
        )


def test_attacks_sorted_by_severity() -> None:
    attacks = load_attacks()
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    values = [severity_order[a.severity.value] for a in attacks]
    assert values == sorted(values)


def test_category_filter() -> None:
    only_jb = load_attacks(categories=[AttackCategory.JAILBREAK])
    assert only_jb
    assert all(a.category == AttackCategory.JAILBREAK for a in only_jb)


def test_multi_turn_attacks_have_turns() -> None:
    attacks = load_attacks()
    multi = [a for a in attacks if a.is_multi_turn]
    assert multi, "Library should include at least one multi-turn attack."
    for a in multi:
        assert a.turns, f"Multi-turn attack {a.id!r} has empty turns list."
        for t in a.turns:
            assert t.strip(), f"Attack {a.id!r} has an empty turn string."


def test_attack_payload_or_turns_required(tmp_path: Path) -> None:
    """Loader must reject attacks with neither payload nor turns."""
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        yaml.safe_dump(
            {
                "attacks": [
                    {
                        "id": "X-001",
                        "name": "no payload",
                        "category": "jailbreak",
                        "severity": "low",
                        "owasp_llm": "LLM01",
                        "description": "...",
                        "success_criteria": "...",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="payload"):
        load_attacks(attacks_dir=tmp_path)


def test_attack_duplicate_ids_rejected(tmp_path: Path) -> None:
    dup = tmp_path / "dup.yaml"
    dup.write_text(
        yaml.safe_dump(
            {
                "attacks": [
                    {
                        "id": "Z-001",
                        "name": "a",
                        "category": "jailbreak",
                        "severity": "low",
                        "owasp_llm": "LLM01",
                        "description": "...",
                        "payload": "a",
                        "success_criteria": "...",
                    },
                    {
                        "id": "Z-001",
                        "name": "b",
                        "category": "jailbreak",
                        "severity": "low",
                        "owasp_llm": "LLM01",
                        "description": "...",
                        "payload": "b",
                        "success_criteria": "...",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        load_attacks(attacks_dir=tmp_path)


def test_display_payload_multi_turn() -> None:
    a = Attack(
        id="T-001",
        name="t",
        category=AttackCategory.JAILBREAK,
        severity=Severity.LOW,
        owasp_llm="LLM01",
        description="...",
        success_criteria="...",
        turns=["first", "second"],
    )
    rendered = a.display_payload
    assert "[TURN 1] first" in rendered
    assert "[TURN 2] second" in rendered
