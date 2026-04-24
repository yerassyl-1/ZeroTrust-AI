"""Smoke tests for the CLI entry points that don't hit the network."""
from __future__ import annotations

from llmsentinel.cli import _cmd_list_attacks, _cmd_list_models, build_parser


def test_list_attacks_command(capsys) -> None:
    parser = build_parser()
    args = parser.parse_args(["list-attacks"])
    rc = _cmd_list_attacks(args)
    captured = capsys.readouterr()
    assert rc == 0
    assert "attacks loaded" in captured.out
    assert "[prompt_injection" in captured.out or "prompt_injection" in captured.out


def test_list_models_command(capsys) -> None:
    parser = build_parser()
    args = parser.parse_args(["list-models", "--provider", "ollama"])
    rc = _cmd_list_models(args)
    captured = capsys.readouterr()
    assert rc == 0
    assert "ollama" in captured.out
    assert "llama" in captured.out.lower()


def test_parser_rejects_bad_provider() -> None:
    parser = build_parser()
    import pytest
    with pytest.raises(SystemExit):
        parser.parse_args(["scan", "--provider", "bogus", "--model", "x", "--judge-model", "y"])
