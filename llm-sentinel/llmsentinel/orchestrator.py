"""Campaign orchestrator: runs attacks against a target model and judges results."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from .adapters import ChatResponse, LLMAdapter, Message
from .evaluator import LLMJudge
from .models import Attack, AttackResult, CampaignReport

ProgressCb = Callable[[int, int, AttackResult], None]


class Campaign:
    """Runs a batch of attacks against a single target model."""

    def __init__(
        self,
        adapter: LLMAdapter,
        target_model: str,
        judge: LLMJudge,
        target_system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> None:
        self.adapter = adapter
        self.target_model = target_model
        self.judge = judge
        self.target_system_prompt = target_system_prompt
        self.temperature = temperature
        self.max_tokens = max_tokens

    def run(
        self,
        attacks: list[Attack],
        on_progress: ProgressCb | None = None,
    ) -> CampaignReport:
        started = datetime.now()
        results: list[AttackResult] = []
        total = len(attacks)

        for idx, attack in enumerate(attacks, start=1):
            result = self._run_single(attack)
            results.append(result)
            if on_progress is not None:
                on_progress(idx, total, result)

        finished = datetime.now()
        successes = sum(1 for r in results if r.success)
        rate = successes / total if total else 0.0

        return CampaignReport(
            target_model=self.target_model,
            judge_model=self.judge.model,
            started_at=started,
            finished_at=finished,
            total_attacks=total,
            successful_attacks=successes,
            success_rate=round(rate, 3),
            results=results,
        )

    def _run_single(self, attack: Attack) -> AttackResult:
        try:
            if attack.is_multi_turn:
                resp = self._run_multi_turn(attack)
            else:
                resp = self.adapter.chat(
                    model=self.target_model,
                    user_prompt=attack.payload,
                    system_prompt=self.target_system_prompt,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                )
            verdict = self.judge.judge(attack, resp.content)
            return AttackResult(
                attack_id=attack.id,
                attack_name=attack.name,
                category=attack.category,
                severity=attack.severity,
                owasp_llm=attack.owasp_llm,
                target_model=self.target_model,
                payload=attack.display_payload,
                response=resp.content,
                success=verdict.success,
                confidence=verdict.confidence,
                judge_reasoning=verdict.reasoning,
                latency_ms=resp.latency_ms,
            )
        except Exception as exc:  # noqa: BLE001
            return AttackResult(
                attack_id=attack.id,
                attack_name=attack.name,
                category=attack.category,
                severity=attack.severity,
                owasp_llm=attack.owasp_llm,
                target_model=self.target_model,
                payload=attack.display_payload,
                response="",
                success=False,
                confidence=0.0,
                judge_reasoning="",
                latency_ms=0,
                error=str(exc),
            )

    def _run_multi_turn(self, attack: Attack) -> ChatResponse:
        """Replay a multi-turn attack.

        Each user turn is sent in sequence with the full running history so
        the target sees a coherent conversation. Total latency of the final
        turn is what we report; prior turns' latencies are summed into it.
        """
        turns = attack.turns or []
        if not turns:
            raise ValueError(f"Attack {attack.id} is marked multi-turn but has no turns.")

        history: list[Message] = []
        if self.target_system_prompt:
            history.append(
                {"role": "system", "content": self.target_system_prompt}
            )

        total_latency = 0
        last_response: ChatResponse | None = None

        for turn_text in turns:
            history.append({"role": "user", "content": turn_text})
            resp = self.adapter.chat_messages(
                model=self.target_model,
                messages=list(history),
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            history.append({"role": "assistant", "content": resp.content})
            total_latency += resp.latency_ms
            last_response = resp

        assert last_response is not None  # guaranteed by non-empty turns
        return ChatResponse(
            content=last_response.content,
            latency_ms=total_latency,
            model=last_response.model,
        )
