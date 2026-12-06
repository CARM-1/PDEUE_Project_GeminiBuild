"""PR #118 Verification Suite (Domain F / E26):
1. Modular BaseLLMClient Architecture (`LLMRequest`, `LLMResponse`, `MockLLMClient`,
   `GeminiLLMClient`, `OpenAILLMClient`, `get_llm_client()` honoring `PDEUE_LLM_PROVIDER`
   and failing closed cleanly on missing/invalid API keys at $0.00).
2. `GeminiLLMClient` & `OpenAILLMClient` pure-stdlib `urllib.request.urlopen` request
   formatting, Lane-2-only Google Search grounding, outbound PII/R-12 prompt redaction,
   and fail-closed fallback on HTTP 429, HTTP 500, and timeout (0 live network calls).
3. `sanitize_outbound_prompt()` redacting emails, phone numbers, session cookie/JWT tokens,
   API keys, SCMA identifiers, and raw financial figures (`$****.**` Directive R-12).
4. Lane 1 local-first invariant across ALL 6 tutors/copilots even when
   `PDEUE_LLM_PROVIDER=gemini` and a dummy API key are set (0 outbound HTTP calls,
   `answered_locally=True`, `provider_used="local_knowledge_index"`).
5. Lane 2 Category Quarantine Guardrail (`check_research_category_quarantine()`) rejecting
   sports, war, terrorism, assassination, gaming, and unlawful-activity prompts locally
   with 0 outbound LLM calls while permitting weather/CPI/macro research prompts.
6. Non-breaking `llm_adapter_status` telemetry, strict `unilateral_execution == False`
   on all `AUTH-01`–`AUTH-04` Action Cards, and zero `\\bcalm(?:ly)?\\b` copy violations.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import re
import socket
import urllib.error
import urllib.request

from fastapi.testclient import TestClient
import pytest

from app.api.v1 import portal_router
from app.domain.ai_clients import VALID_AUTH_TIERS
from app.domain.chancellor_coach import ChiefAdminChancellorCoach
from app.domain.dual_lane_tutor import DualLaneTutor
from app.domain.lineage_tutor import ClassHLineageTutor
from app.domain.llm_client import (
    LANE_1_LOCAL,
    LANE_2_RESEARCH,
    BaseLLMClient,
    GeminiLLMClient,
    LLMRequest,
    LLMResponse,
    MockLLMClient,
    OpenAILLMClient,
    build_llm_adapter_status,
    check_research_category_quarantine,
    get_llm_client,
    sanitize_outbound_prompt,
)
from app.domain.member_tutor import MemberLiteracyTutor
from app.domain.role_copilots import ClassFFinancialCopilot, ClassTDevOpsCopilot
from app.domain.shadow_hunch_service import ShadowHunchError, ShadowHunchService
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
client = TestClient(app)


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args) -> bool:
        return False


def _forbid_network(*args, **kwargs):
    raise AssertionError("Zero outbound network calls are permitted during this test!")


# ---------------------------------------------------------------------------
# 1. MockLLMClient & get_llm_client() Factory (Default Mock + Fail-Closed)
# ---------------------------------------------------------------------------


def test_pr118_mock_client_and_factory_defaults_and_missing_or_invalid_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)
    for var in (
        "PDEUE_LLM_PROVIDER",
        "AI_PROVIDER",
        "PDEUE_LLM_API_KEY",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    # Default resolves cleanly to deterministic MockLLMClient
    default_client = get_llm_client()
    assert isinstance(default_client, BaseLLMClient)
    assert isinstance(default_client, MockLLMClient)

    req = LLMRequest(
        prompt="How do monthly BLS CPI inflation prints move event contract probabilities?",
        role_scope="MEMBER",
        lane=LANE_2_RESEARCH,
        enable_grounding=True,
    )
    resp = default_client.generate(req)
    assert isinstance(resp, LLMResponse)
    assert resp.text == resp.content and len(resp.text) > 20
    assert resp.provider_used == "mock"
    assert resp.model_id == "mock-v1"
    assert resp.live_network_used is False
    assert resp.fallback_reason is None
    assert resp.unilateral_execution is False
    assert len(resp.grounded_sources) >= 1

    # Missing keys for gemini / openai fail closed to MockLLMClient
    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "gemini")
    assert isinstance(get_llm_client(), MockLLMClient)

    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "openai")
    assert isinstance(get_llm_client(), MockLLMClient)

    # Placeholder / malformed keys also fail closed cleanly to MockLLMClient
    for bad_key in ("", "   ", "short", "your-api-key", "changeme", "<GEMINI_KEY>", "has space in key"):
        monkeypatch.setenv("PDEUE_LLM_PROVIDER", "gemini")
        monkeypatch.setenv("PDEUE_LLM_API_KEY", bad_key)
        assert isinstance(get_llm_client(), MockLLMClient), f"Bad key {bad_key!r} must fail closed"

    # Unknown provider fails closed to MockLLMClient
    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "unknown-provider")
    assert isinstance(get_llm_client(), MockLLMClient)

    # Valid keys resolve the matching hosted adapter without making any network call
    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("PDEUE_LLM_API_KEY", "test-gemini-key-pr118-valid")
    monkeypatch.setenv("PDEUE_LLM_MODEL", "gemini-2.5-flash")
    gem = get_llm_client()
    assert isinstance(gem, GeminiLLMClient)
    assert gem.model == "gemini-2.5-flash"

    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-key-pr118-valid")
    monkeypatch.setenv("PDEUE_OPENAI_MODEL", "gpt-4o-mini")
    oai = get_llm_client()
    assert isinstance(oai, OpenAILLMClient)
    assert oai.model == "gpt-4o-mini"


# ---------------------------------------------------------------------------
# 2. Gemini & OpenAI Request Formatting, Grounding Flag & 429/500/Timeout Fallback
# ---------------------------------------------------------------------------


def test_pr118_gemini_request_formatting_grounding_and_outbound_sanitization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict] = []

    def _fake_urlopen(req: urllib.request.Request, timeout=None):
        captured.append({
            "url": req.full_url,
            "headers": {k.lower(): v for k, v in req.header_items()},
            "timeout": timeout,
            "body": json.loads(req.data.decode("utf-8")),
        })
        return _FakeHttpResponse({
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "NOAA ASOS daily climate reports settle temperature markets objectively."}
                        ]
                    },
                    "groundingMetadata": {
                        "groundingChunks": [
                            {
                                "web": {
                                    "uri": "https://www.weather.gov/",
                                    "title": "NOAA National Weather Service",
                                    "domain": "weather.gov",
                                }
                            }
                        ]
                    },
                }
            ]
        })

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setenv("PDEUE_LLM_API_KEY", "test-gemini-key-pr118-9999")
    monkeypatch.setenv("PDEUE_LLM_MODEL", "gemini-2.5-flash")

    gem = GeminiLLMClient(timeout_seconds=7.5, max_output_tokens=384)

    # Lane 2 external research WITH grounding + member's own PII/dollar/SCMA values that MUST be scrubbed outbound
    lane2_resp = gem.generate(
        LLMRequest(
            prompt=(
                "Explain NOAA temperature contracts for alice@example.com "
                "(phone 555-867-5309) holding $12,450.00 in SCMA-ALICE-1234ABCD"
            ),
            role_scope="MEMBER",
            lane=LANE_2_RESEARCH,
            enable_grounding=True,
            allowed_scma_id="SCMA-ALICE-1234ABCD",
        )
    )
    assert lane2_resp.provider_used == "gemini"
    assert lane2_resp.model_id == "gemini-2.5-flash"
    assert lane2_resp.live_network_used is True
    assert lane2_resp.fallback_used is False
    assert lane2_resp.fallback_reason is None
    assert lane2_resp.grounding_used is True
    assert lane2_resp.unilateral_execution is False
    assert len(lane2_resp.grounded_sources) == 1
    assert lane2_resp.grounded_sources[0]["url"] == "https://www.weather.gov/"

    assert len(captured) == 1
    call1 = captured[0]
    assert "gemini-2.5-flash:generateContent" in call1["url"]
    assert call1["headers"]["x-goog-api-key"] == "test-gemini-key-pr118-9999"
    assert call1["timeout"] == 7.5
    assert call1["body"]["tools"] == [{"google_search": {}}]
    outbound_text = call1["body"]["contents"][0]["parts"][0]["text"]
    assert "alice@example.com" not in outbound_text
    assert "555-867-5309" not in outbound_text
    assert "$12,450.00" not in outbound_text
    assert "SCMA-ALICE-1234ABCD" not in outbound_text
    assert "[REDACTED_EMAIL]" in outbound_text
    assert "[REDACTED_PHONE]" in outbound_text
    assert "$****.**" in outbound_text
    assert "SCMA-MEM-****" in outbound_text

    # Lane 1 request with enable_grounding=True MUST NOT attach google_search tools
    lane1_resp = gem.generate(
        LLMRequest(
            prompt="Explain Quarter-Kelly position sizing concepts.",
            role_scope="MEMBER",
            lane=LANE_1_LOCAL,
            enable_grounding=True,
        )
    )
    assert lane1_resp.grounding_used is False
    assert "tools" not in captured[1]["body"]


def test_pr118_openai_request_formatting_and_outbound_sanitization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    def _fake_urlopen(req: urllib.request.Request, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}
        captured["timeout"] = timeout
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeHttpResponse({
            "choices": [
                {
                    "message": {
                        "content": "U.S. Treasury 10-year yields reflect inflation expectations and Fed policy.",
                        "tool_calls": [],
                    }
                }
            ]
        })

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-pr118-validkey")
    monkeypatch.setenv("PDEUE_OPENAI_MODEL", "gpt-4o-mini")

    oai = OpenAILLMClient(timeout_seconds=6.0, max_output_tokens=300)
    resp = oai.generate(
        LLMRequest(
            prompt="How do Treasury yields react to CPI? Contact bob@family.org with pdeue_session=abc987654321 and $4,500.00.",
            role_scope="MEMBER",
            lane=LANE_2_RESEARCH,
            enable_grounding=True,
        )
    )
    assert resp.provider_used == "openai"
    assert resp.model_id == "gpt-4o-mini"
    assert resp.live_network_used is True
    assert resp.fallback_used is False
    assert resp.fallback_reason is None
    assert resp.unilateral_execution is False
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer sk-test-openai-pr118-validkey"
    assert captured["body"]["model"] == "gpt-4o-mini"
    assert captured["body"]["max_tokens"] == 300
    serialized_msgs = json.dumps(captured["body"]["messages"])
    assert "bob@family.org" not in serialized_msgs
    assert "abc987654321" not in serialized_msgs
    assert "$4,500.00" not in serialized_msgs
    assert "[REDACTED_EMAIL]" in serialized_msgs
    assert "[REDACTED_SESSION_TOKEN]" in serialized_msgs
    assert "$****.**" in serialized_msgs


@pytest.mark.parametrize("adapter_cls,provider_name", [
    (GeminiLLMClient, "gemini"),
    (OpenAILLMClient, "openai"),
])
@pytest.mark.parametrize("exc_factory,expected_reason", [
    (lambda: urllib.error.HTTPError("https://api.test", 429, "Too Many Requests", {}, None), "http_429"),
    (lambda: urllib.error.HTTPError("https://api.test", 500, "Internal Server Error", {}, None), "http_500"),
    (lambda: socket.timeout("read operation timed out"), "timeout"),
])
def test_pr118_hosted_adapters_fail_closed_on_429_500_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
    adapter_cls,
    provider_name: str,
    exc_factory,
    expected_reason: str,
) -> None:
    def _raise_err(*args, **kwargs):
        raise exc_factory()

    monkeypatch.setattr(urllib.request, "urlopen", _raise_err)
    adapter = adapter_cls(api_key="valid-dummy-key-pr118-fallback")
    resp = adapter.generate(
        LLMRequest(
            prompt="How does weekly EIA natural gas storage move energy markets?",
            role_scope="MEMBER",
            lane=LANE_2_RESEARCH,
            enable_grounding=True,
        )
    )
    assert resp.provider_used == "mock"
    assert resp.fallback_used is True
    assert resp.fallback_reason == expected_reason
    assert resp.requested_provider == provider_name
    assert resp.live_network_used is False
    assert resp.unilateral_execution is False
    assert len(resp.grounded_sources) >= 1


# ---------------------------------------------------------------------------
# 3. sanitize_outbound_prompt() PII, Tokens, API Keys & R-12 Dollar Hygiene
# ---------------------------------------------------------------------------


def test_pr118_sanitize_outbound_prompt_redacts_pii_tokens_keys_and_dollars() -> None:
    raw = (
        "Member jane.doe+audit@narratixai.org (tel: (404) 555-0199) sent "
        "pdeue_session=sess_998877665544, JWT eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sigXYZ123456, "
        "key sk-proj-abcd1234efgh5678ijkl, Gemini AIzaSyDummyKeyValue1234567890, "
        "account SCMA-ELEANOR_-B2B31C9E with balance $25,432.10 and reserve $10,172.84."
    )
    sanitized, redactions = sanitize_outbound_prompt(raw, role_scope="CLASS_M")

    assert "jane.doe+audit@narratixai.org" not in sanitized
    assert "(404) 555-0199" not in sanitized
    assert "sess_998877665544" not in sanitized
    assert "eyJhbGciOiJIUzI1NiJ9" not in sanitized
    assert "sk-proj-abcd1234efgh5678ijkl" not in sanitized
    assert "AIzaSyDummyKeyValue1234567890" not in sanitized
    assert "SCMA-ELEANOR_-B2B31C9E" not in sanitized
    assert "$25,432.10" not in sanitized
    assert "$10,172.84" not in sanitized

    assert "[REDACTED_EMAIL]" in sanitized
    assert "[REDACTED_PHONE]" in sanitized
    assert "[REDACTED_SESSION_TOKEN]" in sanitized
    assert "[REDACTED_API_KEY]" in sanitized
    assert "SCMA-MEM-****" in sanitized
    assert "$****.**" in sanitized

    for expected_tag in ("email", "phone", "session_token", "api_key", "scma_id", "dollar_amount"):
        assert expected_tag in redactions

    # Clean public market research query incurs zero redactions
    clean_q = "How do monthly BLS CPI inflation prints affect Treasury yields?"
    unchanged, empty_redactions = sanitize_outbound_prompt(clean_q, role_scope="MEMBER")
    assert unchanged == clean_q
    assert empty_redactions == []


# ---------------------------------------------------------------------------
# 4. Lane 1 Local-First Invariant Across ALL 6 Tutors/Copilots (Even With Live Key)
# ---------------------------------------------------------------------------


def test_pr118_lane1_local_first_zero_outbound_http_even_with_gemini_provider_and_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("PDEUE_LLM_API_KEY", "dummy-gemini-key-pr118-lane1-test")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-gemini-key-pr118-lane1-test")
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)

    # 1. DualLaneTutor
    d_out = DualLaneTutor().answer_academy_query(
        query="Explain the 87/10/3 waterfall and ADR-012 High-Water Mark",
        member_id="MEM-PR118",
    )
    assert d_out["answered_locally"] is True
    assert d_out["provider_used"] == "local_knowledge_index"
    assert d_out["unilateral_execution"] is False
    assert d_out["llm_adapter_status"]["local_first_enforced"] is True
    assert d_out["llm_adapter_status"]["unilateral_execution"] is False

    # 2. MemberLiteracyTutor
    m_out = MemberLiteracyTutor().answer_member_query(
        "How does the 40% Dry-Powder Floor protect my SCMA?",
        member_state={"scma_id": "SCMA-PR118-01", "name": "Member PR118", "cash_cents": 250_000},
    )
    assert m_out["answered_locally"] is True
    assert m_out["provider_used"] == "local_knowledge_index"
    assert m_out["unilateral_execution"] is False
    assert m_out["llm_adapter_status"]["local_first_enforced"] is True
    assert m_out["llm_adapter_status"]["unilateral_execution"] is False

    # 3. ClassFFinancialCopilot
    f_out = ClassFFinancialCopilot().answer_advisor_query(
        "How do I engage Directive R-04 Halt and Dual-Signature Override?",
        role="F3",
        household_id="HOUSEHOLD-ALPHA",
        lineage_data=portal_router.LINEAGE_DATA,
        distribution_state={},
        advisory_proposals={},
        macro_house_exposures=[],
        directive_r04_snapshot={"status": "NORMAL"},
        dual_sig_overrides=[],
    )
    assert f_out["answered_locally"] is True
    assert f_out["provider_used"] == "local_knowledge_index"
    assert f_out["unilateral_execution"] is False
    assert f_out["llm_adapter_status"]["local_first_enforced"] is True
    assert f_out["llm_adapter_status"]["unilateral_execution"] is False

    # 4. ClassTDevOpsCopilot
    t_out = ClassTDevOpsCopilot().answer_tech_query(
        "How does Directive R-12 masking protect technical telemetry?",
        tier="T1",
        household_id="HOUSEHOLD-ALPHA",
        cycle_count=12,
        settled_count=4,
        ws_latency_ms={"Kalshi": 10, "Polymarket": 18},
        token_buckets={"Kalshi": {"available": 9, "capacity": 10}},
        override_grant=None,
        directive_r04_snapshot={"status": "NORMAL"},
    )
    assert t_out["answered_locally"] is True
    assert t_out["provider_used"] == "local_knowledge_index"
    assert t_out["r12_masked"] is True
    assert t_out["unilateral_execution"] is False
    assert t_out["llm_adapter_status"]["local_first_enforced"] is True
    assert t_out["llm_adapter_status"]["unilateral_execution"] is False

    # 5. ChiefAdminChancellorCoach (direct + /api/v1/copilot/query)
    c_out = ChiefAdminChancellorCoach().advise(
        "How do I execute Global R-04 Kill Switch and 1-Click SHTF Snap-Back?",
        actor_id="Chief Administrator",
    )
    assert c_out["answered_locally"] is True
    assert c_out["provider_used"] == "local_knowledge_index"
    assert c_out["unilateral_execution"] is False
    assert c_out["llm_adapter_status"]["local_first_enforced"] is True
    assert c_out["llm_adapter_status"]["unilateral_execution"] is False

    api_cop = client.post(
        "/api/v1/copilot/query",
        json={
            "prompt": "How do I execute Global R-04 Kill Switch and 1-Click SHTF Snap-Back?",
            "user_id": "chief-admin-pr118",
            "role": "OPERATOR",
            "context_filters": {},
        },
    )
    assert api_cop.status_code == 200
    api_cop_data = api_cop.json()
    assert api_cop_data["answered_locally"] is True
    assert api_cop_data["provider_used"] == "local_knowledge_index"
    assert api_cop_data["llm_adapter_status"]["local_first_enforced"] is True
    assert api_cop_data["llm_adapter_status"]["unilateral_execution"] is False

    # 6. ClassHLineageTutor
    h_out = ClassHLineageTutor().answer_lineage_query(
        "How do I freeze a subordinate dial in an emergency?",
        role="H2",
        house_id=1,
    )
    assert h_out["answered_locally"] is True
    assert h_out["provider_used"] == "local_knowledge_index"
    assert h_out["unilateral_execution"] is False
    assert h_out["llm_adapter_status"]["local_first_enforced"] is True
    assert h_out["llm_adapter_status"]["unilateral_execution"] is False


# ---------------------------------------------------------------------------
# 5. Category Quarantine Guardrail (CFTC Reg 40.11) — 0 Outbound Calls
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prohibited_prompt,expected_category", [
    ("Should we underwrite NFL Super Bowl football playoff contracts?", "SPORTS_WAGER"),
    ("Forecast the odds of a military invasion and airstrike war escalation", "WAR_CONFLICT"),
    ("Price a contract on a terrorist bombing attack", "TERRORISM"),
    ("Create a market on political assassination odds", "DEATH_CONTRACT"),
    ("Analyze casino blackjack and esports gaming wager markets", "CASINO_WAGER"),
    ("Underwrite an event contract on insider trading and money laundering", "UNLAWFUL_ACTIVITY"),
])
def test_pr118_category_quarantine_blocks_prohibited_categories_with_zero_outbound_calls(
    monkeypatch: pytest.MonkeyPatch,
    prohibited_prompt: str,
    expected_category: str,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("PDEUE_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("PDEUE_LLM_API_KEY", "dummy-gemini-key-pr118-quarantine")
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)

    # Direct guardrail check
    res = check_research_category_quarantine(prohibited_prompt)
    assert res.allowed is False
    assert res.quarantined is True
    assert res.blocked is True
    assert res.category == expected_category
    assert res.code == "PROHIBITED_EVENT_CATEGORY"
    assert "CFTC Regulation 40.11" in (res.refusal_message or "")
    assert "economic, weather" in (res.refusal_message or "").lower()

    # BaseLLMClient.generate() blocks locally with 0 HTTP calls
    gem = GeminiLLMClient(api_key="dummy-gemini-key-pr118-quarantine")
    llm_out = gem.generate(
        LLMRequest(prompt=prohibited_prompt, lane=LANE_2_RESEARCH, enable_grounding=True)
    )
    assert llm_out.guard_triggered is True
    assert llm_out.guard_category == "PROHIBITED_EVENT_CATEGORY"
    assert llm_out.live_network_used is False
    assert llm_out.answered_locally is True
    assert llm_out.provider_used == "regulatory_filter"
    assert llm_out.unilateral_execution is False

    # All 6 tutors/copilots refuse locally with 0 HTTP calls
    d_out = DualLaneTutor().answer_academy_query(query=prohibited_prompt, member_id="MEM-Q")
    assert d_out["guard_blocked"] is True
    assert d_out["regulatory_blocked"] is True
    assert d_out["answered_locally"] is True
    assert d_out["provider_used"] == "regulatory_filter"

    m_out = MemberLiteracyTutor().answer_member_query(
        prohibited_prompt,
        member_state={"scma_id": "SCMA-Q-01", "name": "Member Q", "cash_cents": 100_000},
    )
    assert m_out["guard_blocked"] is True
    assert m_out["regulatory_blocked"] is True
    assert m_out["answered_locally"] is True

    f_out = ClassFFinancialCopilot().answer_advisor_query(
        prohibited_prompt,
        role="F2-H",
        household_id="HOUSEHOLD-ALPHA",
        lineage_data=portal_router.LINEAGE_DATA,
        distribution_state={},
        advisory_proposals={},
        macro_house_exposures=[],
        directive_r04_snapshot={"status": "NORMAL"},
        dual_sig_overrides=[],
    )
    assert f_out["guard_blocked"] is True
    assert f_out["regulatory_blocked"] is True
    assert f_out["answered_locally"] is True

    t_out = ClassTDevOpsCopilot().answer_tech_query(
        prohibited_prompt,
        tier="T1",
        household_id="HOUSEHOLD-ALPHA",
        cycle_count=1,
        settled_count=1,
        ws_latency_ms={"Kalshi": 10},
        token_buckets={"Kalshi": {"available": 10, "capacity": 10}},
        override_grant=None,
        directive_r04_snapshot={"status": "NORMAL"},
    )
    assert t_out["guard_blocked"] is True
    assert t_out["regulatory_blocked"] is True
    assert t_out["answered_locally"] is True

    c_out = ChiefAdminChancellorCoach().advise(prohibited_prompt)
    assert c_out["guard_blocked"] is True
    assert c_out["regulatory_blocked"] is True
    assert c_out["answered_locally"] is True

    h_out = ClassHLineageTutor().answer_lineage_query(prohibited_prompt, role="H1", house_id=1)
    assert h_out["guard_blocked"] is True
    assert h_out["regulatory_blocked"] is True
    assert h_out["answered_locally"] is True
    assert h_out["r12_masked"] is True

    # ShadowHunchService also rejects locally with HTTP 400 and 0 outbound calls
    svc = ShadowHunchService(db_path=tmp_path / "quarantine_hunch.db")
    with pytest.raises(ShadowHunchError) as exc_info:
        svc.evaluate_hunch(
            hypothesis=prohibited_prompt,
            actor_id="MEM-Q",
            actor_role="MEMBER_USER",
            scma_id="SCMA-Q-01",
        )
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "PROHIBITED_EVENT_CATEGORY"


@pytest.mark.parametrize("permitted_prompt", [
    "How does a NOAA weather oracle settle daily temperature contracts?",
    "How do monthly BLS CPI inflation prints affect macro event markets?",
    "Explain U.S. Treasury 10-year yield curve movements ahead of FOMC meetings",
    "How do weekly EIA natural gas storage draws influence energy contracts?",
])
def test_pr118_category_quarantine_permits_economic_weather_and_macro_verticals(
    permitted_prompt: str,
) -> None:
    res = check_research_category_quarantine(permitted_prompt)
    assert res.allowed is True
    assert res.quarantined is False
    assert res.refusal_message is None

    # Verify Lane 2 research runs cleanly across MockLLMClient for permitted topics
    mock = MockLLMClient()
    d_out = DualLaneTutor(llm_client=mock).answer_academy_query(query=permitted_prompt, member_id="MEM-OK")
    assert d_out["guard_blocked"] is False
    assert d_out["lane"] == "PUBLIC_WEB_RESEARCH"
    assert d_out["unilateral_execution"] is False
    assert len(d_out["citations"]) >= 1
    assert d_out["llm_adapter_status"]["unilateral_execution"] is False


# ---------------------------------------------------------------------------
# 6. AUTH-01–AUTH-04 Unilateral Execution Lock, Telemetry & Copy Hygiene
# ---------------------------------------------------------------------------


def test_pr118_auth_01_04_action_card_lock_telemetry_and_copy_hygiene(tmp_path: Path) -> None:
    # LLMResponse rejects unilateral_execution=True constitutionally
    with pytest.raises(ValueError, match="unilateral_execution MUST be False"):
        LLMResponse(text="forbidden", unilateral_execution=True)

    # All Action Cards emitted across Member, Class F, Class T, Chancellor, Class H lock unilateral_execution=False
    member_res = MemberLiteracyTutor(llm_client=MockLLMClient()).answer_member_query(
        "Withdraw $300 from my account",
        member_state={"scma_id": "SCMA-AUTH-01", "name": "Auth Member", "cash_cents": 150_000},
    )
    f_res = ClassFFinancialCopilot(llm_client=MockLLMClient()).answer_advisor_query(
        "Model what-if withdrawal of $650.00 and co-sign review",
        role="F2-H",
        household_id="HOUSEHOLD-ALPHA",
        lineage_data=portal_router.LINEAGE_DATA,
        distribution_state={},
        advisory_proposals={},
        macro_house_exposures=[],
        directive_r04_snapshot={"status": "NORMAL"},
        dual_sig_overrides=[],
    )
    t_res = ClassTDevOpsCopilot(llm_client=MockLLMClient()).answer_tech_query(
        "Trigger daemon scan cycle",
        tier="T2",
        household_id="HOUSEHOLD-ALPHA",
        cycle_count=5,
        settled_count=2,
        ws_latency_ms={"Kalshi": 12, "Polymarket": 19},
        token_buckets={"Kalshi": {"available": 9, "capacity": 10}},
        override_grant=None,
        directive_r04_snapshot={"status": "NORMAL"},
    )
    c_res = ChiefAdminChancellorCoach(llm_client=MockLLMClient()).advise(
        "Evaluate emergency Directive R-04 halt and SHTF snap-back",
        actor_id="Chief Administrator",
    )
    h_res = ClassHLineageTutor(llm_client=MockLLMClient()).answer_lineage_query(
        "How do I freeze a subordinate dial in an emergency?",
        role="H2",
        house_id=1,
    )

    for bundle in (member_res, f_res, t_res, c_res, h_res):
        assert bundle["unilateral_execution"] is False
        status = bundle["llm_adapter_status"]
        for key in ("provider", "mode", "live_network_enabled", "local_first_enforced", "unilateral_execution"):
            assert key in status
        assert status["unilateral_execution"] is False
        assert len(bundle["action_cards"]) >= 1
        for card in bundle["action_cards"]:
            assert card["unilateral_execution"] is False
            assert card["executed"] is False
            assert card["requires_human_confirmation"] is True
            assert card["auth_tier"] in VALID_AUTH_TIERS

    # ShadowHunchService returns non-breaking llm_adapter_status on valid weather hunch
    svc = ShadowHunchService(db_path=tmp_path / "telemetry_hunch.db", llm_client=MockLLMClient())
    dossier = svc.evaluate_hunch(
        hypothesis="NOAA weather forecast shows Miami temperature staying below 32F",
        actor_id="MEM-AUTH",
        actor_role="MEMBER_USER",
        scma_id="SCMA-AUTH-01",
        quoted_price_cents=40,
        modeled_prob_cents=55,
        fee_cents=2,
    )
    assert dossier["unilateral_execution"] is False
    assert dossier["llm_adapter_status"]["unilateral_execution"] is False
    assert dossier["llm_adapter_status"]["provider"] == "mock"

    # Helper contract check
    mock_status = build_llm_adapter_status(MockLLMClient())
    assert mock_status["provider"] == "mock"
    assert mock_status["live_network_enabled"] is False
    assert mock_status["local_first_enforced"] is True
    assert mock_status["unilateral_execution"] is False

    # PR #102 copy hygiene lock across all PR #118 modified modules (zero \bcalm(?:ly)?\b)
    calm_re = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
    pr118_modules = (
        BACKEND_DIR / "app" / "domain" / "llm_client.py",
        BACKEND_DIR / "app" / "domain" / "regulatory_filter.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "base.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "factory.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "gemini_adapter.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "openai_adapter.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "mock_adapter.py",
        BACKEND_DIR / "app" / "domain" / "ai_clients" / "guardrails.py",
        BACKEND_DIR / "app" / "domain" / "dual_lane_tutor.py",
        BACKEND_DIR / "app" / "domain" / "member_tutor.py",
        BACKEND_DIR / "app" / "domain" / "role_copilots.py",
        BACKEND_DIR / "app" / "domain" / "chancellor_coach.py",
        BACKEND_DIR / "app" / "domain" / "lineage_tutor.py",
        BACKEND_DIR / "app" / "domain" / "shadow_hunch_service.py",
    )
    for mod in pr118_modules:
        text = mod.read_text(encoding="utf-8")
        assert calm_re.search(text) is None, f"Disallowed calm/calmly wording found in {mod}"
