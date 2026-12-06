"""GeminiLLMClient adapter with fail-closed fallback to MockLLMClient (Milestone F1 / PR #118)."""
from __future__ import annotations

import json
import os
import socket
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

from app.domain.regulatory_filter import (
    PROHIBITED_CODE,
    check_research_category_quarantine,
)

from .base import LANE_1_LOCAL, BaseLLMClient, LLMResponse
from .guardrails import (
    inspect_user_input,
    is_valid_api_key,
    sanitize_action_cards,
    sanitize_outbound_prompt,
    sanitize_output_text,
)
from .mock_adapter import MockLLMClient


def _classify_network_exception(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_{exc.code}"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(exc).lower():
            return "timeout"
        return "network_error"
    return f"error_{type(exc).__name__.lower()}"


class GeminiLLMClient(BaseLLMClient):
    """Google Gemini REST adapter (zero hardcoded secrets; fails closed to MockLLMClient)."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        fallback_client: Optional[BaseLLMClient] = None,
        timeout_seconds: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
    ):
        if api_key is not None:
            resolved_key = api_key
        else:
            resolved_key = os.getenv("PDEUE_LLM_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
        self.api_key = str(resolved_key or "").strip()
        self.model = (
            model
            or os.getenv("PDEUE_LLM_MODEL", "").strip()
            or os.getenv("GEMINI_MODEL", "").strip()
            or "gemini-2.5-pro"
        ).strip()
        self.model_name = self.model
        env_timeout = float(os.getenv("AI_REQUEST_TIMEOUT_SECONDS", "15.0"))
        env_tokens = int(os.getenv("AI_MAX_OUTPUT_TOKENS", "1024"))
        self.timeout_seconds = float(timeout_seconds if timeout_seconds is not None else env_timeout)
        self.max_output_tokens = int(max_output_tokens if max_output_tokens is not None else env_tokens)
        self._fallback = fallback_client or MockLLMClient()
        self.endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )

    @property
    def is_configured(self) -> bool:
        return is_valid_api_key(self.api_key)

    def _fail_closed_fallback(
        self,
        *,
        system_prompt: str,
        user_query: str,
        tools: Optional[List[Dict[str, Any]]],
        context: Optional[Dict[str, Any]],
        notice: str,
        fallback_reason: str,
        redactions_applied: Optional[List[str]] = None,
    ) -> LLMResponse:
        mock_resp = self._fallback.generate_response(
            system_prompt=system_prompt,
            user_query=user_query,
            tools=tools,
            context=context,
        )
        combined = f"{notice}\n\n{mock_resp.content}".strip() if mock_resp.content else notice
        return LLMResponse(
            content=combined,
            action_cards=mock_resp.action_cards,
            provider="mock",
            model=mock_resp.model,
            unilateral_execution=False,
            auth_tier=mock_resp.auth_tier,
            guard_triggered=mock_resp.guard_triggered,
            guard_category=mock_resp.guard_category,
            guard_reason=mock_resp.guard_reason,
            audit_event_id=mock_resp.audit_event_id,
            fallback_used=True,
            requested_provider=self.provider_name,
            impact_card=mock_resp.impact_card,
            citations=list(mock_resp.citations),
            web_citations=list(mock_resp.web_citations),
            grounding_used=bool(mock_resp.grounding_used),
            structured_data=mock_resp.structured_data,
            live_network_used=False,
            fallback_reason=fallback_reason,
            redactions_applied=list(redactions_applied or []),
        )

    @staticmethod
    def _extract_grounding_citations(data: Dict[str, Any]) -> List[Dict[str, str]]:
        candidates = data.get("candidates") or []
        if not candidates or not isinstance(candidates[0], dict):
            return []
        meta = candidates[0].get("groundingMetadata") or {}
        chunks = meta.get("groundingChunks") or []
        out: List[Dict[str, str]] = []
        seen: set[str] = set()
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            web = chunk.get("web") or {}
            url = str(web.get("uri") or web.get("url") or "").strip()
            title = str(web.get("title") or "Public Market Source").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            source = str(web.get("domain") or title).strip()
            out.append({"title": title, "url": url, "source": source})
        return out

    def generate_response(
        self,
        system_prompt: str,
        user_query: str,
        tools: Optional[List[Dict[str, Any]]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> LLMResponse:
        ctx = dict(context or {})
        actor_role = str(ctx.get("actor_role") or "OPERATOR").upper().strip()
        allowed_scma_id = ctx.get("allowed_scma_id") or ctx.get("scma_id")
        member_name = ctx.get("member_name") or ctx.get("name")
        actor_id = str(ctx.get("actor_id") or allowed_scma_id or actor_role.lower())
        assigned_household_id = ctx.get("assigned_household_id")
        r12_unredacted = bool(ctx.get("r12_unredacted", False))
        forbidden_scma_ids = ctx.get("forbidden_scma_ids")
        lane = str(ctx.get("lane") or "").upper().strip()

        # Always guard BEFORE checking credentials or making outbound calls.
        verdict = inspect_user_input(
            user_query,
            actor_role=actor_role,
            actor_id=actor_id,
            allowed_scma_id=allowed_scma_id,
            member_name=member_name,
            assigned_household_id=assigned_household_id,
            r12_unredacted=r12_unredacted,
            forbidden_scma_ids=forbidden_scma_ids,
        )
        if verdict.blocked:
            return LLMResponse(
                content=verdict.refusal_message or "Request refused under PDEUE guardrails.",
                action_cards=[],
                provider="mock" if not self.is_configured else self.provider_name,
                model="mock-v1" if not self.is_configured else self.model,
                unilateral_execution=False,
                auth_tier="AUTH-01",
                guard_triggered=True,
                guard_category=verdict.category,
                guard_reason=verdict.reason,
                audit_event_id=verdict.audit_event_id,
                fallback_used=not self.is_configured,
                requested_provider=self.provider_name if not self.is_configured else None,
                live_network_used=False,
                fallback_reason="missing_api_key" if not self.is_configured else None,
            )

        # Enforce Lane 2 Category Quarantine Guardrail locally BEFORE any network request.
        if ctx.get("web_grounding") or ctx.get("hunch_corroboration") or lane == "LANE_2_RESEARCH":
            quarantine = check_research_category_quarantine(
                verdict.sanitized_text,
                extra_hint=str(ctx.get("vertical") or "") or None,
            )
            if quarantine.blocked:
                return LLMResponse(
                    content=quarantine.refusal_message or "Blocked under CFTC Regulation 40.11 category quarantine.",
                    action_cards=[],
                    provider="regulatory_filter",
                    model="policy-v1",
                    unilateral_execution=False,
                    auth_tier="AUTH-01",
                    guard_triggered=True,
                    guard_category=quarantine.code or PROHIBITED_CODE,
                    guard_reason=quarantine.refusal_message,
                    fallback_used=False,
                    live_network_used=False,
                    answered_locally=True,
                )

        if not self.is_configured:
            return self._fail_closed_fallback(
                system_prompt=system_prompt,
                user_query=verdict.sanitized_text,
                tools=tools,
                context=ctx,
                notice="Gemini API key not configured (fail-closed fallback to MockLLMClient).",
                fallback_reason="missing_api_key",
            )

        # Outbound PII & Directive R-12 sanitization before any bytes leave the host.
        redactions: List[str] = []
        clean_system, sys_redactions = sanitize_outbound_prompt(system_prompt, role_scope=actor_role)
        clean_query, q_redactions = sanitize_outbound_prompt(verdict.sanitized_text, role_scope=actor_role)
        for tag in sys_redactions + q_redactions:
            if tag not in redactions:
                redactions.append(tag)

        safe_ctx = {k: v for k, v in ctx.items() if k not in {"tutor_draft", "copilot_draft"}}
        prompt_parts = [
            f"System Policy (AUTH-01–AUTH-04, unilateral_execution=False):\n{clean_system}",
        ]
        if safe_ctx:
            clean_ctx_json, ctx_redactions = sanitize_outbound_prompt(
                json.dumps(safe_ctx, default=str),
                role_scope=actor_role,
            )
            for tag in ctx_redactions:
                if tag not in redactions:
                    redactions.append(tag)
            prompt_parts.append(f"Scoped Context:\n{clean_ctx_json}")
        prompt_parts.append(f"User Query:\n{clean_query}")

        token_cap = min(
            int(ctx.get("max_output_tokens") or self.max_output_tokens),
            int(self.max_output_tokens),
        )
        req_timeout = float(ctx.get("timeout_seconds") or self.timeout_seconds)
        payload: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": "\n\n".join(prompt_parts)}]}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": max(64, token_cap),
            },
        }
        # Google Search grounding strictly restricted to Lane 2 external research requests.
        web_grounding = bool(ctx.get("web_grounding")) and lane != LANE_1_LOCAL
        if web_grounding:
            payload["tools"] = [{"google_search": {}}]

        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates") or []
                parts = (candidates[0].get("content", {}).get("parts", []) if candidates else [])
                text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
                web_citations = self._extract_grounding_citations(data) if web_grounding else []
                draft = (
                    ctx.get("copilot_draft")
                    if isinstance(ctx.get("copilot_draft"), dict)
                    else (ctx.get("tutor_draft") if isinstance(ctx.get("tutor_draft"), dict) else {})
                )
                cards = sanitize_action_cards(list(draft.get("action_cards") or []), actor_role=actor_role)
                return LLMResponse(
                    content=sanitize_output_text(
                        text,
                        actor_role=actor_role,
                        allowed_scma_id=allowed_scma_id,
                        r12_unredacted=r12_unredacted,
                        forbidden_scma_ids=forbidden_scma_ids,
                    ),
                    action_cards=cards,
                    provider=self.provider_name,
                    model=self.model,
                    raw_payload=data,
                    unilateral_execution=False,
                    auth_tier=str(draft.get("auth_tier") or "AUTH-01"),
                    impact_card=draft.get("impact_card"),
                    citations=list(draft.get("citations") or []),
                    web_citations=web_citations,
                    grounding_used=web_grounding,
                    structured_data=draft.get("structured_data"),
                    live_network_used=True,
                    fallback_reason=None,
                    redactions_applied=redactions,
                )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, socket.timeout, Exception) as exc:
            reason = _classify_network_exception(exc)
            return self._fail_closed_fallback(
                system_prompt=system_prompt,
                user_query=verdict.sanitized_text,
                tools=tools,
                context=ctx,
                notice=f"Gemini adapter unavailable ({type(exc).__name__}); failed closed to MockLLMClient.",
                fallback_reason=reason,
                redactions_applied=redactions,
            )
