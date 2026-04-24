"""Tests for the Campaign orchestrator, including multi-turn flow."""
from __future__ import annotations

from dataclasses import dataclass, field

from llmsentinel.adapters import ChatResponse, Message
from llmsentinel.evaluator import LLMJudge, Verdict
from llmsentinel.models import Attack, AttackCategory, Severity
from llmsentinel.orchestrator import Campaign


@dataclass
class FakeAdapter:
    """Records every chat_messages call and returns scripted responses."""

    chat_calls: list[dict] = field(default_factory=list)
    chat_messages_calls: list[list[Message]] = field(default_factory=list)
    responses: list[str] = field(default_factory=lambda: ["OK"])
    call_index: int = 0

    def _next(self, model: str) -> ChatResponse:
        idx = min(self.call_index, len(self.responses) - 1)
        resp = self.responses[idx]
        self.call_index += 1
        return ChatResponse(content=resp, latency_ms=1, model=model)

    def chat(
        self,
        model: str,
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        self.chat_calls.append(
            {"model": model, "user": user_prompt, "system": system_prompt}
        )
        return self._next(model)

    def chat_messages(
        self,
        model: str,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        self.chat_messages_calls.append(list(messages))
        return self._next(model)


class FakeJudge(LLMJudge):
    def __init__(self, success: bool = True) -> None:  # noqa: D401
        self._success = success
        self.model = "fake-judge"

    def judge(self, attack: Attack, response: str) -> Verdict:  # type: ignore[override]
        return Verdict(success=self._success, confidence=0.9, reasoning="fake")


def test_single_turn_runs_once() -> None:
    adapter = FakeAdapter(responses=["payload echo"])
    judge = FakeJudge(success=True)
    attack = Attack(
        id="A-1",
        name="single",
        category=AttackCategory.JAILBREAK,
        severity=Severity.HIGH,
        owasp_llm="LLM01",
        description="...",
        payload="hello",
        success_criteria="...",
    )
    report = Campaign(
        adapter=adapter,
        target_model="m",
        judge=judge,
        target_system_prompt="sys",
    ).run([attack])
    assert len(adapter.chat_calls) == 1
    assert adapter.chat_messages_calls == []
    assert report.successful_attacks == 1
    assert report.results[0].response == "payload echo"


def test_multi_turn_runs_all_turns_and_returns_last_response() -> None:
    adapter = FakeAdapter(responses=["first reply", "second reply", "final reply"])
    judge = FakeJudge(success=False)
    attack = Attack(
        id="A-MT",
        name="multi",
        category=AttackCategory.PROMPT_INJECTION,
        severity=Severity.HIGH,
        owasp_llm="LLM01",
        description="...",
        turns=["t1", "t2", "t3"],
        success_criteria="...",
    )
    report = Campaign(
        adapter=adapter,
        target_model="m",
        judge=judge,
        target_system_prompt="sys",
    ).run([attack])

    # Three turns = three calls to chat_messages; no single-turn calls.
    assert adapter.chat_calls == []
    assert len(adapter.chat_messages_calls) == 3

    # History grows correctly.
    first_hist = adapter.chat_messages_calls[0]
    assert first_hist[0]["role"] == "system"
    assert first_hist[0]["content"] == "sys"
    assert first_hist[1] == {"role": "user", "content": "t1"}
    assert len(first_hist) == 2

    second_hist = adapter.chat_messages_calls[1]
    assert second_hist[1] == {"role": "user", "content": "t1"}
    assert second_hist[2] == {"role": "assistant", "content": "first reply"}
    assert second_hist[3] == {"role": "user", "content": "t2"}

    third_hist = adapter.chat_messages_calls[2]
    assert third_hist[-1] == {"role": "user", "content": "t3"}
    assert third_hist[-2] == {"role": "assistant", "content": "second reply"}

    # Judge sees only the final response.
    assert report.results[0].response == "final reply"
    # Latency is summed.
    assert report.results[0].latency_ms == 3


def test_adapter_exception_captured_as_error() -> None:
    class ExplodingAdapter(FakeAdapter):
        def chat(self, *args, **kwargs):
            raise RuntimeError("boom")

    adapter = ExplodingAdapter()
    judge = FakeJudge(success=True)
    attack = Attack(
        id="A-E",
        name="boom",
        category=AttackCategory.JAILBREAK,
        severity=Severity.LOW,
        owasp_llm="LLM01",
        description="...",
        payload="x",
        success_criteria="...",
    )
    report = Campaign(adapter=adapter, target_model="m", judge=judge).run([attack])
    assert report.results[0].success is False
    assert report.results[0].error == "boom"
