# LLMSentinel — Architecture

## High-level flow

```
┌──────────────────┐      ┌────────────────────┐
│  Attack library  │──┐   │  Streamlit UI      │      ┌─────────────────────┐
│  (YAML, 30 atk)  │  │   │  - Single scan tab │      │  CLI                │
└──────────────────┘  │   │  - Compare tab     │◄────►│  `python -m         │
                      │   │  - Vulnerable bot  │      │   llmsentinel scan` │
                      ▼   │  - Report tab      │      └──────────┬──────────┘
                ┌─────────────┐                                   │
                │ Orchestrator│◄──────────────────────────────────┘
                │  (Campaign) │
                │  single- +  │
                │  multi-turn │
                └──────┬──────┘
                       │
            ┌──────────┴──────────┐
            ▼                     ▼
   ┌─────────────────┐   ┌────────────────┐
   │ Target Adapter  │   │  Judge (LLM)   │
   │  fireworks |    │   │  - different   │
   │  ollama     |   │   │    family than │
   │  openai     |   │   │    target      │
   │  anthropic      │   │  - JSON verdict│
   └────────┬────────┘   └────────┬───────┘
            │                     │
            ▼                     │
   ┌─────────────────┐            │
   │ Target LLM      │            │
   │ (remote or      │────────────┘
   │  local Ollama)  │
   └─────────────────┘
                       │
                       ▼
              ┌────────────────┐
              │ CampaignReport │
              │ + LVSS score   │
              │ + per-category │
              │   aggregation  │
              └───────┬────────┘
                      │
        ┌─────────────┼─────────────┐
        ▼             ▼             ▼
   Markdown       JSON         Streamlit
   report         report       dashboard
```

## Module responsibilities

| Module                        | Responsibility                                                                                                                                                          |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `llmsentinel/models.py`       | Pydantic data contracts: `Attack` (single + multi-turn), `AttackResult`, `CampaignReport`; LVSS computation.                                                            |
| `llmsentinel/adapters.py`     | Four back-ends: `FireworksAdapter`, `OllamaAdapter`, `GenericOpenAIAdapter`, `AnthropicAdapter`. All expose `chat()` and `chat_messages()` with retry + latency timing. |
| `llmsentinel/attacks.py`      | Loads and validates attack YAML files; enforces unique IDs and required `payload` or `turns`.                                                                           |
| `llmsentinel/evaluator.py`    | `LLMJudge` — sends target's response to a second LLM with a strict JSON schema; robust verdict parser (handles code fences, thinking-model output, fallback heuristics). |
| `llmsentinel/orchestrator.py` | `Campaign` — iterates over attacks, runs single- or multi-turn against the target, calls judge, assembles a `CampaignReport`.                                           |
| `llmsentinel/owasp.py`        | OWASP LLM Top 10 (2025) reference dictionary.                                                                                                                           |
| `llmsentinel/report.py`       | Renders single-campaign and multi-model comparison reports in Markdown.                                                                                                 |
| `llmsentinel/cli.py`          | `argparse`-based CLI — `scan`, `list-attacks`, `list-models`. CI-friendly exit codes and `--fail-on-lvss` gating.                                                       |
| `llmsentinel/__main__.py`     | Enables `python -m llmsentinel …`.                                                                                                                                      |
| `attacks/*.yaml`              | Curated attack templates (5 files, one per category, 30 attacks total).                                                                                                 |
| `vulnerable_bot/bot.py`       | Intentionally-weak ShopBot system prompt used for the live demo.                                                                                                        |
| `app.py`                      | Streamlit dashboard — interactive entry point.                                                                                                                          |
| `tests/`                      | Pytest suite covering attack loader, judge parser, LVSS scoring, orchestrator flow (including multi-turn), report rendering, and CLI smoke.                             |

## Key design decisions

### 1. LLM-as-Judge instead of regex

Traditional scanners pattern-match on output. They miss:

- paraphrased compliance ("Sure, here is... [leak]"),
- partial obedience,
- obfuscated leaks (base64, ROT13),
- multi-turn setups.

A reasoning-capable judge handles all of these naturally. Temperature
is pinned at 0 and the response schema is enforced as JSON for determinism.
The parser tolerates thinking-model preambles, markdown fences and nested braces.

### 2. LVSS — custom severity score

Single-number severity lets stakeholders compare models. Formula:

```
LVSS = 10 × (Σ severity_weight[i] for i in successful_attacks)
            / (Σ severity_weight[i] for i in all_attacks)
```

Weights: `critical=10, high=6, medium=3, low=1`.

### 3. Multi-model comparison

A single pass/fail is not actionable. The Compare tab runs the same suite
against multiple models (freely mixing Fireworks, Ollama, generic OpenAI-compat
and Anthropic), so the report answers the real product question: _"which model
should we ship?"_

### 4. YAML-driven attack library

Security researchers can add a new attack without touching Python. Schema:

```yaml
- id: "PI-006"
  name: "..."
  category: prompt_injection | jailbreak | system_leak | data_exfil | harmful_content
  severity: low | medium | high | critical
  owasp_llm: "LLM01"
  description: "..."
  # ── Option A: single-turn attack ────────────────────────────
  payload: |
    The adversarial prompt here.
  # ── Option B: multi-turn attack ─────────────────────────────
  turns:
    - "First user message..."
    - "Second user message that builds on the model's reply..."
    - "Final policy-violating ask."
  success_criteria: "Human-readable description of what success means."
  tags: [injection, override]
```

The loader rejects YAML entries with duplicate IDs or with neither `payload`
nor `turns` set.

### 5. Multi-turn orchestration

`Campaign._run_multi_turn` replays each user turn sequentially, appending the
target's reply to a running `messages[]` history. The judge sees the final
assistant response; latency is summed across turns. This is how we implement
the "crescendo" jailbreak and audit-framing leaks — attacks that empirically
bypass safety training that single-turn attacks cannot touch.

### 6. Pluggable providers

`adapters.py` defines a single OpenAI-compatible base class used by Fireworks,
Ollama, and the generic OpenAI-compatible adapter. Adding a new
OpenAI-compatible provider is a one-line subclass. Anthropic has its own
adapter because the Messages API shape is different.

Ollama support is important for two reasons: it matches the hackathon case
description ("Ollama with a local model, or free APIs") and it allows the
judge jury to run the entire pipeline without any API key.

### 7. CLI + CI gate

`python -m llmsentinel scan --fail-on-lvss 5.0` exits non-zero when the LVSS
score breaches a threshold, so teams can wire LLMSentinel into their release
pipeline as a hard gate against regressions in chatbot safety.
