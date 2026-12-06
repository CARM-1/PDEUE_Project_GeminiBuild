"""Modular BaseLLMClient Adapter, Outbound Prompt Sanitizer & Telemetry (Domain F / PR #118).

Provides a single, clean pure-stdlib Adapter Pattern entrypoint built on top of the
constitutionally bounded ``BaseLLMClient`` hierarchy:

- ``MockLLMClient``: Deterministic offline provider ($0 CI default when
  ``PDEUE_LLM_PROVIDER`` / ``AI_PROVIDER`` is unset or ``mock``, or when hosted
  API keys are missing/invalid). Returns structured plain-English teaching answers
  and deterministic mock web citations for Lane 2 public market research.
- ``GeminiLLMClient``: Activates when ``PDEUE_LLM_PROVIDER=gemini`` (or
  ``AI_PROVIDER=gemini``) and a valid ``PDEUE_LLM_API_KEY`` / ``GEMINI_API_KEY``
  is configured; reads ``PDEUE_LLM_MODEL`` / ``GEMINI_MODEL``; supports optional
  Google Search grounding strictly on Lane 2 external research requests.
- ``OpenAILLMClient``: Activates when ``PDEUE_LLM_PROVIDER=openai`` (or
  ``AI_PROVIDER=openai``) and a valid ``OPENAI_API_KEY`` is configured; reads
  ``PDEUE_OPENAI_MODEL`` / ``OPENAI_MODEL``; swappable without modifying routers
  or templates.

Constitutional & Hygiene Invariants:
- ``unilateral_execution = False`` enforced across every adapter & response.
- ``sanitize_outbound_prompt()`` strips PII, session tokens, API keys, SCMA IDs,
  and raw dollar balances (Directive R-12 ``$****.**``) before any outbound call.
- ``check_research_category_quarantine()`` enforces CFTC Regulation 40.11 locally
  with 0 outbound calls on prohibited categories.
- Per-request timeout & output token cap enforced on hosted adapters with
  fail-closed fallback to ``MockLLMClient`` on HTTP 429 / 5xx / timeout / errors.
- Zero imports of live trading ledgers, risk envelopes, or banking credentials.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

from app.domain.ai_clients.base import (
    LANE_1_LOCAL,
    LANE_2_RESEARCH,
    BaseLLMClient,
    LLMRequest,
    LLMResponse,
)
from app.domain.ai_clients.gemini_adapter import GeminiLLMClient
from app.domain.ai_clients.guardrails import (
    is_valid_api_key,
    sanitize_outbound_prompt,
)
from app.domain.ai_clients.mock_adapter import MockLLMClient
from app.domain.ai_clients.openai_adapter import OpenAILLMClient
from app.domain.regulatory_filter import (
    ResearchCategoryQuarantineResult,
    check_research_category_quarantine,
)

DEFAULT_AI_PROVIDER = "mock"


def get_llm_client(
    provider_override: Optional[str] = None,
    *,
    fail_closed_to_mock: bool = True,
    timeout_seconds: Optional[float] = None,
    max_output_tokens: Optional[int] = None,
) -> BaseLLMClient:
    """Resolve an active ``BaseLLMClient`` adapter from ``PDEUE_LLM_PROVIDER`` / ``AI_PROVIDER``.

    Default behavior (zero-cost deterministic CI):
    - When ``PDEUE_LLM_PROVIDER`` (and ``AI_PROVIDER``) is unset or ``mock``, returns ``MockLLMClient``.
    - When ``gemini`` is requested and a valid ``PDEUE_LLM_API_KEY`` / ``GEMINI_API_KEY`` is set,
      returns ``GeminiLLMClient``.
    - When ``openai`` is requested and a valid ``OPENAI_API_KEY`` is set, returns ``OpenAILLMClient``.
    - When ``fail_closed_to_mock=True`` (default) and a requested provider's API key is missing
      or invalid (or provider is unknown), fails closed cleanly to ``MockLLMClient`` with zero network calls.
    """
    if provider_override is not None:
        raw_provider = provider_override
    else:
        raw_provider = (
            os.getenv("PDEUE_LLM_PROVIDER", "").strip()
            or os.getenv("AI_PROVIDER", "").strip()
            or DEFAULT_AI_PROVIDER
        )
    provider = (raw_provider or DEFAULT_AI_PROVIDER).strip().lower()

    if provider == "gemini":
        client: BaseLLMClient = GeminiLLMClient(
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )
        if fail_closed_to_mock and not client.is_configured:
            return MockLLMClient(
                timeout_seconds=timeout_seconds or 15.0,
                max_output_tokens=max_output_tokens or 1024,
            )
        return client

    if provider == "openai":
        client = OpenAILLMClient(
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )
        if fail_closed_to_mock and not client.is_configured:
            return MockLLMClient(
                timeout_seconds=timeout_seconds or 15.0,
                max_output_tokens=max_output_tokens or 1024,
            )
        return client

    return MockLLMClient(
        timeout_seconds=timeout_seconds or 15.0,
        max_output_tokens=max_output_tokens or 1024,
    )


def build_llm_adapter_status(
    client: Optional[BaseLLMClient] = None,
    *,
    local_first_enforced: bool = True,
    answered_locally: bool = False,
    fallback_used: bool = False,
    fallback_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Return read-only, backwards-compatible adapter status telemetry for tutor/copilot responses."""
    resolved = client if client is not None else get_llm_client(fail_closed_to_mock=True)
    provider = str(getattr(resolved, "provider_name", "mock") or "mock").strip().lower()
    model_id = str(getattr(resolved, "model_name", "mock-v1") or "mock-v1")
    configured = bool(getattr(resolved, "is_configured", False))
    live_network_enabled = bool(provider in {"gemini", "openai"} and configured and not fallback_used)

    if fallback_used:
        mode = "fail_closed_fallback"
    elif live_network_enabled:
        mode = "hosted_research_only"
    else:
        mode = "mock_offline"

    return {
        "provider": provider,
        "mode": mode,
        "live_network_enabled": live_network_enabled,
        "local_first_enforced": bool(local_first_enforced),
        "unilateral_execution": False,
        "model_id": model_id,
        "answered_locally": bool(answered_locally),
        "fallback_used": bool(fallback_used),
        "fallback_reason": fallback_reason,
    }


__all__ = [
    "BaseLLMClient",
    "DEFAULT_AI_PROVIDER",
    "GeminiLLMClient",
    "LANE_1_LOCAL",
    "LANE_2_RESEARCH",
    "LLMRequest",
    "LLMResponse",
    "MockLLMClient",
    "OpenAILLMClient",
    "ResearchCategoryQuarantineResult",
    "build_llm_adapter_status",
    "check_research_category_quarantine",
    "get_llm_client",
    "is_valid_api_key",
    "sanitize_outbound_prompt",
]
