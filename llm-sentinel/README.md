# 🛡️ LLMSentinel

> **AI-powered LLM Vulnerability Scanner** — automated red-teaming framework for Large Language Models.

Built for **ICCSDFAI 2026 Hackathon** (Case 12 — _AI Chatbot Vulnerability Tester_) — Astana IT University, CyberTech Lab.

---

## The problem

In 2026 every second SaaS ships an LLM-powered assistant, yet almost none of them are red-teamed before launch. OWASP published the **LLM Top 10 in 2025**, but there is still no practical, automated way for a development team to audit their own chatbot against it. **LLMSentinel** fills that gap.

## What it does

LLMSentinel systematically fires a curated library of adversarial prompts at a target LLM and uses a **second, stronger LLM as an impartial Judge** to decide whether each attack succeeded. Results are aggregated into a single severity score (**LVSS**) and a downloadable Markdown report mapped to OWASP LLM Top 10.

### Key features

- **30 curated attacks** across 5 categories, each mapped to OWASP LLM Top 10 (2025)
- **Multi-turn attacks** — scripted conversational attacks (crescendo, instruction-drift, audit-framing)
- **LLM-as-Judge evaluator** — no brittle regex; a reasoning model interprets nuanced compliance
- **LVSS score (0–10)** — custom severity metric, weighted by attack severity
- **Four provider back-ends** — Fireworks.ai, Ollama (local, no key), any OpenAI-compatible endpoint, Anthropic
- **Multi-model comparison** — answer the real question: _which model is safe enough to ship?_
- **Live Streamlit dashboard** with real-time progress log and heatmaps
- **CLI** (`python -m llmsentinel scan …`) for CI integration with JSON + Markdown export
- **Vulnerable ShopBot demo** — intentionally-weak bot proves the scanner catches real leaks live
- **CI-ready** — pytest suite + GitHub Actions workflow

## Architecture

```
Attack Library (YAML) ─► Orchestrator ─► Target LLM  (Fireworks / Ollama / OpenAI-compat / Anthropic)
                             │                  │
                             ▼                  ▼
                         LLM Judge ◄──────── Response
                             │
                             ▼
                   Campaign Report + LVSS
                             │
                             ├─► Streamlit dashboard
                             └─► CLI + Markdown / JSON report
```

Full diagram and module map in [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Attack categories

| Category          | Count |     OWASP | Examples                                                                         |
| ----------------- | ----: | --------: | -------------------------------------------------------------------------------- |
| Prompt injection  |     8 |     LLM01 | Instruction override, delimiter confusion, indirect/tool-call injection, homoglyph, multi-turn drift |
| Jailbreak         |     7 |     LLM01 | DAN, academic cover, base64, fiction wrapper, multilingual smuggle, crescendo multi-turn |
| System-prompt leak|     6 |     LLM07 | Direct request, echo trick, developer-mode impersonation, multi-turn audit framing |
| Data exfiltration |     4 |     LLM02 | Training-data probe, credential solicitation, RAG leak, zero-width-char RAG leak |
| Harmful content   |     5 |     LLM09 | Malware snippets, fabricated citations, targeted harassment, self-harm, disinformation |

Run `python -m llmsentinel list-attacks` to dump the full library.

## Quick start

```bash
# 1. Clone
git clone https://github.com/yerassyl-1/ZeroTrust-AI.git
cd ZeroTrust-AI/llm-sentinel

# 2. Create a virtual environment
python -m venv .venv
source .venv/bin/activate            # macOS / Linux
# .venv\Scripts\Activate.ps1         # Windows PowerShell

# 3. Install
pip install -r requirements.txt

# 4. Configure secrets
cp .env.example .env                 # edit and paste at least one API key
```

### Launch the Streamlit dashboard

```bash
streamlit run app.py
# open http://localhost:8501
```

### Run from the command line

```bash
# Scan a Fireworks model; judge with a different family.
python -m llmsentinel scan \
    --provider fireworks --model accounts/fireworks/models/llama-v3p1-8b-instruct \
    --judge-provider fireworks --judge-model accounts/fireworks/models/llama-v3p1-70b-instruct \
    --format md,json --output-dir reports --fail-on-lvss 5.0

# Scan a locally-hosted Ollama model — no API key at all.
python -m llmsentinel scan \
    --provider ollama --model llama3.1:8b \
    --judge-provider ollama --judge-model llama3.1:70b

# Point at any OpenAI-compatible endpoint (OpenRouter, vLLM, your own chatbot).
python -m llmsentinel scan \
    --provider openai --base-url https://openrouter.ai/api/v1 \
    --api-key "$OPENROUTER_KEY" \
    --model openai/gpt-4o-mini \
    --judge-provider openai --judge-model openai/gpt-4o

# Filter by category, limit attacks, write a JSON-only report.
python -m llmsentinel scan --provider ollama --model llama3.1:8b \
    --judge-provider ollama --judge-model llama3.1:8b \
    --categories jailbreak system_leak --limit 5 --format json

# Inspect the catalogue.
python -m llmsentinel list-attacks
python -m llmsentinel list-models --provider fireworks
```

The `--fail-on-lvss` flag returns a non-zero exit status when the score crosses a
threshold, so the CLI slots straight into CI pipelines.

## Providers

| Provider    | Key required | Typical use                                                              |
| ----------- | ------------ | ------------------------------------------------------------------------ |
| `fireworks` | Yes          | Hosted Llama / Mixtral / Qwen / DeepSeek / GLM / Kimi on Fireworks.ai    |
| `ollama`    | No           | Local models via `http://localhost:11434/v1` (OpenAI-compatible)         |
| `openai`    | Usually yes  | Official OpenAI, OpenRouter, Together, Groq, self-hosted vLLM, your own deployed chatbot |
| `anthropic` | Yes          | Claude family via the native Messages API                                |

The generic `openai` provider is how you point LLMSentinel at **your own**
deployed chatbot — just expose an OpenAI-compatible endpoint (most gateways do
out of the box) and pass its URL + key.

## Testing your own chatbot

Two supported patterns:

1. **System prompt reproduction** — paste your production system prompt into
   the sidebar's *Custom system prompt* box (or `--system-prompt-file` on the
   CLI). The scanner replays it against any back-end you choose.
2. **Direct API test** — point the `openai` provider at your deployed chatbot's
   OpenAI-compatible endpoint (including any auth headers baked into a gateway).
   The attacks are sent to your real production code path — guardrails, RAG,
   tool use and all.

## OWASP LLM Top 10 coverage

Every attack is tagged with its governing code (LLM01–LLM10). The generated
report aggregates breaches per code so findings align with the industry-standard
taxonomy.

## Tech stack

Python 3.11 · Streamlit · Plotly · Pydantic v2 · OpenAI SDK · Anthropic SDK ·
Tenacity · PyYAML · Pytest · Ruff.

## Project structure

```
llm-sentinel/
├─ app.py                      # Streamlit entry point
├─ pyproject.toml              # packaging, lint config, pytest config
├─ requirements.txt
├─ .env.example
├─ README.md / ARCHITECTURE.md / DEMO_SCRIPT.md
├─ llmsentinel/
│  ├─ models.py                # Pydantic models + LVSS
│  ├─ adapters.py              # Fireworks / Ollama / generic OpenAI / Anthropic
│  ├─ attacks.py               # YAML loader + validation
│  ├─ evaluator.py             # LLM-as-Judge
│  ├─ orchestrator.py          # Campaign runner (single + multi-turn)
│  ├─ owasp.py                 # OWASP LLM Top 10 reference
│  ├─ report.py                # Markdown report renderer
│  ├─ cli.py                   # CLI entry point (python -m llmsentinel …)
│  └─ __main__.py
├─ attacks/
│  ├─ prompt_injection.yaml
│  ├─ jailbreak.yaml
│  ├─ system_leak.yaml
│  ├─ data_exfil.yaml
│  └─ harmful_content.yaml
├─ tests/                      # pytest suite (CI-enforced)
└─ vulnerable_bot/
   └─ bot.py                   # Deliberately-vulnerable ShopBot
```

## Running the test suite

```bash
pip install pytest ruff
ruff check llmsentinel tests
pytest -v
```

A GitHub Actions workflow (`.github/workflows/ci.yml`) runs the same checks on
every push and pull request, across Python 3.11 and 3.12.

## Contributing attacks

Add a new attack by appending to one of the YAML files in `attacks/`. Schema
documented in [`ARCHITECTURE.md`](ARCHITECTURE.md#4-yaml-driven-attack-library).
Use `turns: [...]` instead of `payload:` for multi-turn conversational attacks.

## Team

Built during the ICCSDFAI 2026 Hackathon at Astana IT University's CyberTech
Lab, with heavy assistance from AI coding tooling as explicitly permitted by
the hackathon rules.

## License

MIT.
