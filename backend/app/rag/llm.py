"""Configurable LLM provider (LangChain chat models).

Providers: ``ollama`` (local, default for development), ``anthropic`` and ``openai`` (any OpenAI-compatible
endpoint via LLM_BASE_URL), ``none`` (no generation: extractive answers only) and ``fake`` (scripted, tests).
API keys come only from the environment.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.core.config import get_settings


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    provider: str
    model: str
    external: bool  # data leaves the HealthMax deployment


class ScriptedChatModel(BaseChatModel):
    """Test double: returns ``responder(prompt_text)``."""

    responder: Callable[[str], str] = lambda _prompt: "INSUFFICIENT_EVIDENCE"

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        prompt = "\n".join(str(m.content) for m in messages)
        text = self.responder(prompt)
        msg = AIMessage(
            content=text,
            usage_metadata={
                "input_tokens": len(prompt) // 4,
                "output_tokens": len(text) // 4,
                "total_tokens": (len(prompt) + len(text)) // 4,
            },
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


_fake = ScriptedChatModel()


def set_fake_responder(fn: Callable[[str], str]) -> None:
    """Tests only: script the ``fake`` provider."""
    _fake.responder = fn


class ModelNotAllowedError(ValueError):
    pass


def resolve_model(model: str | None) -> str:
    """The requested answer model if it is configured (LLM_MODEL or LLM_ALTERNATIVE_MODELS), else an error."""
    s = get_settings()
    if model is None or model == s.llm_model:
        return s.llm_model
    if model not in s.llm_models:
        raise ModelNotAllowedError(f"Model '{model}' is not available. Choose one of: {', '.join(s.llm_models)}.")
    return model


def provider_info(model: str | None = None) -> ProviderInfo | None:
    s = get_settings()
    if s.llm_provider == "none":
        return None
    return ProviderInfo(s.llm_provider, resolve_model(model), s.llm_is_external)


@lru_cache(maxsize=4)
def _build(model: str) -> BaseChatModel | None:
    s = get_settings()
    if s.llm_provider == "none":
        return None
    if s.llm_provider == "fake":
        return _fake
    if s.llm_provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model,
            base_url=s.llm_base_url or "http://localhost:11434",
            temperature=s.llm_temperature,
            num_predict=s.llm_max_tokens,
            reasoning=False,  # no hidden chain-of-thought text in answers (e.g. Qwen3 "thinking")
            keep_alive="30m",  # keep the model in GPU memory between questions (first load can take 30 s+)
            client_kwargs={"timeout": s.llm_timeout_seconds},
        )
    if s.llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        if not s.anthropic_api_key:
            raise RuntimeError("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY")
        return ChatAnthropic(
            model=model,
            anthropic_api_key=s.anthropic_api_key,
            temperature=s.llm_temperature,
            max_tokens=s.llm_max_tokens,
            default_request_timeout=s.llm_timeout_seconds,
            max_retries=2,
        )
    from langchain_openai import ChatOpenAI

    if not s.openai_api_key:
        raise RuntimeError("LLM_PROVIDER=openai requires OPENAI_API_KEY")
    return ChatOpenAI(
        model=model,
        api_key=s.openai_api_key,
        base_url=s.llm_base_url,
        temperature=s.llm_temperature,
        max_tokens=s.llm_max_tokens,
        timeout=s.llm_timeout_seconds,
        max_retries=2,
    )


def get_chat_model(model: str | None = None) -> BaseChatModel | None:
    return _build(resolve_model(model))


def ping(timeout: float = 2.0) -> str:
    """Reachability of the configured local LLM for metrics and alerts (Phase 9): "ok", "disabled", "external"
    (cloud providers are not probed; that would send traffic off the deployment) or "error: <type>". Not part of
    readiness: when the LLM is down the API stays up and answers degrade to quotes (see rag_service)."""
    s = get_settings()
    if s.llm_provider in ("none", "fake"):
        return "disabled"
    if s.llm_provider != "ollama":
        return "external"
    import json
    import urllib.request

    try:
        url = (s.llm_base_url or "http://localhost:11434").rstrip("/") + "/api/tags"
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - configured local endpoint
            names = {m.get("name") for m in json.loads(r.read()).get("models", [])}
        return "ok" if s.llm_model in names else "error: ModelNotPulled"
    except Exception as exc:  # noqa: BLE001 - reported as a status
        return f"error: {type(exc).__name__}"


def reset() -> None:
    _build.cache_clear()
