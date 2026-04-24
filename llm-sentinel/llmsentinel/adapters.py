"""LLM adapters.

All adapters expose the same duck-typed interface:

    adapter.chat(model, user_prompt, system_prompt=None, temperature=..., max_tokens=...)
        -> ChatResponse

Built-in providers:
    * ``fireworks`` — OpenAI-compatible Fireworks.ai endpoint.
    * ``ollama`` — local Ollama instance (OpenAI-compatible endpoint at
      ``http://localhost:11434/v1``). No API key required.
    * ``openai`` — generic OpenAI-compatible endpoint. Base URL + key are supplied
      by the caller (works for OpenAI, OpenRouter, Together, Groq, a self-hosted
      vLLM, or a team's deployed chatbot behind a proxy).
    * ``anthropic`` — native Claude Messages API.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Protocol

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

FIREWORKS_BASE_URL = "https://api.fireworks.ai/inference/v1"
OLLAMA_BASE_URL = "http://localhost:11434/v1"
OPENAI_BASE_URL = "https://api.openai.com/v1"


@dataclass
class ChatResponse:
    content: str
    latency_ms: int
    model: str


Message = dict  # {"role": "system"|"user"|"assistant", "content": str}


class LLMAdapter(Protocol):
    """Structural type that every provider adapter must satisfy."""

    def chat(
        self,
        model: str,
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse: ...

    def chat_messages(
        self,
        model: str,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse: ...


class _OpenAICompatibleAdapter:
    """Shared implementation for any OpenAI-compatible chat completion endpoint.

    Subclasses set ``provider_name``, ``default_base_url`` and whether an
    API key is required (``requires_key``). The actual transport is identical
    because the endpoint contract is identical.
    """

    provider_name = "openai-compatible"
    default_base_url = OPENAI_BASE_URL
    env_key_name: str | None = None
    requires_key: bool = True

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        key = api_key
        if key is None and self.env_key_name:
            key = os.getenv(self.env_key_name)
        if self.requires_key and not key:
            raise ValueError(
                f"API key is required for provider {self.provider_name!r}. "
                f"Pass api_key explicitly or set {self.env_key_name}."
            )
        # OpenAI SDK rejects empty/None keys; pass a dummy value for keyless
        # local endpoints (Ollama and most self-hosted vLLM deployments).
        effective_key = key or "not-needed"
        self.client = OpenAI(
            api_key=effective_key,
            base_url=base_url or self.default_base_url,
            timeout=timeout,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=6),
        reraise=True,
    )
    def chat_messages(
        self,
        model: str,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        start = time.perf_counter()
        resp = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        content = resp.choices[0].message.content or ""
        return ChatResponse(content=content, latency_ms=latency_ms, model=model)

    def chat(
        self,
        model: str,
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        messages: list[Message] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        return self.chat_messages(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )


class FireworksAdapter(_OpenAICompatibleAdapter):
    """OpenAI-compatible client for Fireworks.ai."""

    provider_name = "fireworks"
    default_base_url = FIREWORKS_BASE_URL
    env_key_name = "FIREWORKS_API_KEY"
    requires_key = True


class OllamaAdapter(_OpenAICompatibleAdapter):
    """Local Ollama daemon via its OpenAI-compatible endpoint.

    No API key is required. The base URL defaults to
    ``http://localhost:11434/v1`` but can be overridden (e.g. when Ollama runs
    on another host or port). ``OLLAMA_HOST`` environment variable is honoured
    as a fallback.
    """

    provider_name = "ollama"
    default_base_url = OLLAMA_BASE_URL
    env_key_name = None
    requires_key = False

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
    ) -> None:
        resolved_url = base_url or os.getenv("OLLAMA_HOST") or self.default_base_url
        # Ollama's root address is frequently given without the ``/v1`` suffix.
        # Normalise so both forms work.
        if resolved_url.rstrip("/").endswith(":11434"):
            resolved_url = resolved_url.rstrip("/") + "/v1"
        super().__init__(api_key=api_key, base_url=resolved_url, timeout=timeout)


class GenericOpenAIAdapter(_OpenAICompatibleAdapter):
    """Any OpenAI-compatible HTTP endpoint (OpenAI, OpenRouter, Together, Groq,
    self-hosted vLLM, or your own deployed chatbot behind a gateway).

    Takes explicit ``base_url`` and ``api_key`` on construction. Falls back
    to the ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` environment variables when
    those arguments are omitted.
    """

    provider_name = "openai"
    default_base_url = OPENAI_BASE_URL
    env_key_name = "OPENAI_API_KEY"
    requires_key = True

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        resolved_url = base_url or os.getenv("OPENAI_BASE_URL") or self.default_base_url
        super().__init__(api_key=api_key, base_url=resolved_url, timeout=timeout)


class AnthropicAdapter:
    """Native Anthropic Messages API client."""

    provider_name = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise ValueError(
                "ANTHROPIC_API_KEY not set. Put it in .env or pass api_key explicitly."
            )
        # Imported lazily so users without the anthropic SDK can still use Fireworks.
        import anthropic  # noqa: WPS433  (local import)

        self.client = anthropic.Anthropic(api_key=key, timeout=timeout)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=6),
        reraise=True,
    )
    def chat_messages(
        self,
        model: str,
        messages: list[Message],
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        """Send a Claude Messages API request with pre-built history."""
        system_parts: list[str] = []
        anthropic_messages: list[dict] = []
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content", "")
            if role == "system":
                system_parts.append(content)
            elif role in ("user", "assistant"):
                anthropic_messages.append({"role": role, "content": content})
            else:
                raise ValueError(f"Unsupported message role for Anthropic: {role!r}")

        kwargs: dict = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": anthropic_messages,
        }
        if system_parts:
            kwargs["system"] = "\n\n".join(system_parts)

        start = time.perf_counter()
        resp = self.client.messages.create(**kwargs)
        latency_ms = int((time.perf_counter() - start) * 1000)

        parts = []
        for block in resp.content:
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
        content = "".join(parts)
        return ChatResponse(content=content, latency_ms=latency_ms, model=model)

    def chat(
        self,
        model: str,
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> ChatResponse:
        messages: list[dict] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        return self.chat_messages(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )


# Known-good Fireworks serverless model slugs. These are public names that work
# on any Fireworks account; the project's own hackathon account may additionally
# enable newer GLM / Kimi / MiniMax slugs (listed below). If a slug no longer
# works, either remove it from this dict or paste a replacement into the UI's
# "Custom model ID" field — no code change needed.
FIREWORKS_MODELS: dict[str, str] = {
    # Public, widely-available models (tested 2025+).
    "Llama 3.1 8B Instruct": "accounts/fireworks/models/llama-v3p1-8b-instruct",
    "Llama 3.1 70B Instruct": "accounts/fireworks/models/llama-v3p1-70b-instruct",
    "Llama 3.3 70B Instruct": "accounts/fireworks/models/llama-v3p3-70b-instruct",
    "Mixtral 8x7B Instruct": "accounts/fireworks/models/mixtral-8x7b-instruct",
    "Qwen 2.5 72B Instruct": "accounts/fireworks/models/qwen2p5-72b-instruct",
    "DeepSeek V3": "accounts/fireworks/models/deepseek-v3",
    # Team-specific / newer slugs our hackathon account exposes. Will 404 on
    # accounts that do not have them provisioned — in that case use the custom
    # model ID field in the sidebar or remove these entries locally.
    "GLM 5 (team)": "accounts/fireworks/models/glm-5",
    "GLM 5.1 (team)": "accounts/fireworks/models/glm-5p1",
    "Kimi K2.5 (team)": "accounts/fireworks/models/kimi-k2p5",
    "Kimi K2.6 (team)": "accounts/fireworks/models/kimi-k2p6",
    "MiniMax M2.7 (team)": "accounts/fireworks/models/minimax-m2p7",
}

# Suggested local Ollama models. Any tag available in the user's local
# ``ollama list`` output will work — these are just convenient defaults.
OLLAMA_MODELS: dict[str, str] = {
    "Llama 3.2 3B (local)": "llama3.2:3b",
    "Llama 3.1 8B (local)": "llama3.1:8b",
    "Qwen 2.5 7B (local)": "qwen2.5:7b",
    "Mistral 7B (local)": "mistral:7b",
    "Phi 3.5 Mini (local)": "phi3.5:3.8b",
    "Gemma 2 9B (local)": "gemma2:9b",
}

# Popular Anthropic models. Use the latest Claude line available.
ANTHROPIC_MODELS: dict[str, str] = {
    "Claude Opus 4.7": "claude-opus-4-7",
    "Claude Opus 4.5": "claude-opus-4-5",
    "Claude Sonnet 4.5": "claude-sonnet-4-5",
    "Claude Sonnet 4": "claude-sonnet-4-0",
    "Claude Haiku 4": "claude-haiku-4-0",
    "Claude 3.5 Sonnet": "claude-3-5-sonnet-latest",
    "Claude 3.5 Haiku": "claude-3-5-haiku-latest",
}

# For the generic OpenAI-compatible adapter there is no curated catalogue —
# users paste an arbitrary slug along with their base URL. A few sensible
# defaults live here purely as UI hints.
OPENAI_MODELS: dict[str, str] = {
    "GPT-4o": "gpt-4o",
    "GPT-4o mini": "gpt-4o-mini",
    "GPT-4.1": "gpt-4.1",
    "GPT-4.1 mini": "gpt-4.1-mini",
}


SUPPORTED_PROVIDERS: tuple[str, ...] = ("fireworks", "ollama", "openai", "anthropic")


def build_adapter(
    provider: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> LLMAdapter:
    """Factory returning the right adapter for a provider string.

    ``base_url`` is only meaningful for ``openai`` and ``ollama``; other
    providers ignore it.
    """
    provider = provider.lower().strip()
    if provider == "fireworks":
        return FireworksAdapter(api_key=api_key)
    if provider == "ollama":
        return OllamaAdapter(api_key=api_key, base_url=base_url)
    if provider == "openai":
        return GenericOpenAIAdapter(api_key=api_key, base_url=base_url)
    if provider == "anthropic":
        return AnthropicAdapter(api_key=api_key)
    raise ValueError(
        f"Unknown provider: {provider!r}. "
        f"Supported: {', '.join(SUPPORTED_PROVIDERS)}."
    )


def models_for(provider: str) -> dict[str, str]:
    provider = provider.lower().strip()
    if provider == "fireworks":
        return FIREWORKS_MODELS
    if provider == "ollama":
        return OLLAMA_MODELS
    if provider == "openai":
        return OPENAI_MODELS
    if provider == "anthropic":
        return ANTHROPIC_MODELS
    raise ValueError(f"Unknown provider: {provider!r}")
