"""PR #104 Backend Verification Suite:
1. Schema-validated local Walkthrough Catalog (`walkthroughs.json`) & `GET /api/v1/portal/companion/walkthroughs`
   covering all 12 portals and major sub-tabs with valid steps, spotlight coordinates, local stage assets,
   and interactive "Your Turn" checkpoints.
2. Role class (`CLASS_M`, `CLASS_F`, `CLASS_T`, `CLASS_H`, `CHIEF_ADMIN`, sub-roles) and `portal_route` filtering.
3. Local-First AI Tutors remain 100% local (0 outbound LLM calls even when API keys are set) and surface
   role-authorized Interactive Walkthrough deep links (`/companion?walkthrough=<id>`).
4. PR #102 copy hygiene lock (0 `\\bcalm(?:ly)?\\b` matches), zero external CDN tags, 12/12 dual-served HTML
   byte-for-byte parity, and `/companion` header voice switcher + Full-Screen Walkthrough Theater DOM markers.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
WALKTHROUGHS_JSON = STATIC_DIR / "media" / "playbooks" / "walkthroughs.json"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.ai_clients.gemini_adapter import GeminiLLMClient  # noqa: E402
from app.domain.ai_clients.openai_adapter import OpenAILLMClient  # noqa: E402
from app.domain.local_knowledge_index import LocalKnowledgeIndex  # noqa: E402
from app.domain.training_media_registry import (  # noqa: E402
    REQUIRED_WALKTHROUGH_PORTALS,
    load_walkthrough_catalog,
    validate_walkthrough_catalog,
)
from app.main import app  # noqa: E402

client = TestClient(app)

CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(r"""<(?:script[^>]+src|link[^>]+href)=["']https?://""", re.IGNORECASE)

TWELVE_PORTAL_TEMPLATES = (
    "activate.html",
    "advisor.html",
    "community.html",
    "companion.html",
    "dashboard.html",
    "heritage.html",
    "heritage_tree.html",
    "home.html",
    "lineage_house.html",
    "login.html",
    "member.html",
    "tech.html",
)


def test_walkthrough_catalog_validates_all_12_portals_subtabs_spotlights_and_checkpoints() -> None:
    catalog = load_walkthrough_catalog()
    errors = validate_walkthrough_catalog(catalog)
    assert errors == [], f"Walkthrough catalog validation errors: {errors}"

    resp = client.get("/api/v1/portal/companion/walkthroughs")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["zero_cdn"] is True
    assert payload["portal_count"] == 12
    assert set(REQUIRED_WALKTHROUGH_PORTALS).issubset(set(payload["covered_portals"]))
    assert payload["total_walkthroughs"] >= 15

    by_id = {wt["walkthrough_id"]: wt for wt in payload["walkthroughs"]}
    # Verify major sub-tabs coverage across /member, /community, /community/heritage/tree, /advisor, /admin/tech, /lineage/house/{id}, /dashboard
    member_subtabs = set()
    for wt in payload["walkthroughs"]:
        if wt["portal_route"] == "/member":
            member_subtabs.update(wt["sub_tabs"])
    assert any("Orientation" in s for s in member_subtabs)
    assert any("Risk Dial" in s for s in member_subtabs)
    assert any("Distribution" in s for s in member_subtabs)
    assert any("Shadow Paper" in s for s in member_subtabs)

    dashboard_subtabs = set()
    for wt in payload["walkthroughs"]:
        if wt["portal_route"] == "/dashboard":
            dashboard_subtabs.update(wt["sub_tabs"])
    assert len(dashboard_subtabs) >= 4, f"Expected all 4 Chief Admin cockpit tabs covered, got {dashboard_subtabs}"

    # Verify key interactive "Your Turn" checkpoints
    assert any(st.get("interactive") for st in by_id["wt-member-vault"]["steps"])
    assert any(st.get("interactive") and "Spin Off Branch" in st.get("action_label", "") for st in by_id["wt-heritage-tree-studio"]["steps"])
    assert any(st.get("interactive") and "Revoke Session" in st.get("action_label", "") for st in by_id["wt-dashboard-tab4-governance-sessions"]["steps"])


@pytest.mark.parametrize(
    "role_filter,expected_family",
    [
        ("CLASS_M", "CLASS_M"),
        ("CLASS_F", "CLASS_F"),
        ("CLASS_T", "CLASS_T"),
        ("CLASS_H", "CLASS_H"),
        ("CHIEF_ADMIN", "CHIEF_ADMIN"),
    ],
)
def test_walkthroughs_endpoint_filters_by_role_family_and_portal_route(
    role_filter: str,
    expected_family: str,
) -> None:
    resp = client.get("/api/v1/portal/companion/walkthroughs", params={"role_class": role_filter})
    assert resp.status_code == 200
    data = resp.json()
    assert data["matched_count"] >= 1
    assert all(wt["role_family"] == expected_family for wt in data["walkthroughs"])

    # Verify /lineage/house/1 normalizes cleanly to /lineage/house/{id}
    house_resp = client.get("/api/v1/portal/companion/walkthroughs", params={"portal_route": "/lineage/house/1"})
    assert house_resp.status_code == 200
    house_data = house_resp.json()
    assert house_data["matched_count"] >= 1
    assert all(wt["portal_route"] == "/lineage/house/{id}" for wt in house_data["walkthroughs"])


def test_local_first_tutors_link_walkthroughs_with_zero_outbound_llm_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key-pr104")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key-pr104")

    gemini_spy = MagicMock(side_effect=AssertionError("GeminiLLMClient must NOT be called for local portal how-to"))
    openai_spy = MagicMock(side_effect=AssertionError("OpenAILLMClient must NOT be called for local portal how-to"))
    monkeypatch.setattr(GeminiLLMClient, "generate_response", gemini_spy)
    monkeypatch.setattr(OpenAILLMClient, "generate_response", openai_spy)

    idx = LocalKnowledgeIndex()
    assert idx.stats()["walkthrough_count"] >= 15
    assert idx.stats()["zero_network"] is True

    # 1. Class M how-to question links to /companion?walkthrough=... and NEVER exposes Chief Admin walkthroughs
    m_hit = idx.query("How do I use the Downward-Only Risk Dial and Distribution Gateway on /member?", role="CLASS_M")
    assert m_hit.matched is True
    assert len(m_hit.walkthrough_refs) >= 1
    assert any(ref["url"].startswith("/companion?walkthrough=") for ref in m_hit.walkthrough_refs)
    assert all(not ref["walkthrough_id"].startswith("wt-dashboard") for ref in m_hit.walkthrough_refs)
    assert "/companion?walkthrough=" in m_hit.answer

    # 2. Community Dual-Lane Tutor returns answered_locally=True and surfaces walkthrough link with 0 LLM calls
    comm_resp = client.post(
        "/api/v1/portal/community/academy/ask-tutor",
        json={"member_id": "MEM-PR104", "query": "How do I spin off a branch in the Interactive Family Tree Studio?"},
    )
    assert comm_resp.status_code == 200
    comm = comm_resp.json()
    assert comm["answered_locally"] is True
    assert comm["provider_used"] == "local_knowledge_index"
    assert comm["unilateral_execution"] is False
    assert len(comm.get("walkthrough_refs") or []) >= 1
    assert any(ref["url"] == "/companion?walkthrough=wt-heritage-tree-studio" for ref in comm["walkthrough_refs"])
    assert "/companion?walkthrough=" in comm["university_pointer"]

    # 3. Member Tutor endpoint returns walkthrough_refs locally
    mem_resp = client.post(
        "/api/v1/portal/member/tutor",
        json={"question": "How do I lower my Downward-Only Risk Dial on /member?", "scma_id": "SCMA-ELEANOR_-B2B31C9E"},
    )
    assert mem_resp.status_code == 200
    mem = mem_resp.json()
    assert mem["answered_locally"] is True
    assert mem["unilateral_execution"] is False
    assert len(mem.get("walkthrough_refs") or []) >= 1
    assert any(ref["url"].startswith("/companion?walkthrough=") for ref in mem["walkthrough_refs"])

    # 4. Chief Admin Chancellor Coach surfaces Tab 4 session revocation walkthrough locally
    ca_resp = client.post(
        "/api/v1/copilot/query",
        json={
            "prompt": "How do I revoke a lost device session on /dashboard Tab 4?",
            "user_id": "CA-FOUNDER",
            "role": "OPERATOR",
            "context_filters": {},
        },
    )
    assert ca_resp.status_code == 200
    ca = ca_resp.json()
    assert ca["answered_locally"] is True
    assert ca["unilateral_execution"] is False
    assert len(ca.get("walkthrough_refs") or []) >= 1
    assert any(ref["url"] == "/companion?walkthrough=wt-dashboard-tab4-governance-sessions" for ref in ca["walkthrough_refs"])

    assert gemini_spy.call_count == 0
    assert openai_spy.call_count == 0


def test_pr104_copy_hygiene_zero_cdn_12_portal_parity_and_companion_controls() -> None:
    # 1. Copy hygiene lock across PR #104 touched files
    targets = [
        WALKTHROUGHS_JSON,
        API_V1_DIR / "companion.html",
        STATIC_DIR / "companion.html",
        BACKEND_DIR / "app" / "domain" / "training_media_registry.py",
        BACKEND_DIR / "app" / "domain" / "local_knowledge_index.py",
        BACKEND_DIR / "app" / "api" / "v1" / "portal_router.py",
    ]
    violations: list[str] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if CALM_WORD_RE.search(line):
                violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert violations == [], f"Disallowed phrasing found:\n" + "\n".join(violations)

    # 2. 12/12 dual-served HTML byte-for-byte parity & zero external CDNs
    for name in TWELVE_PORTAL_TEMPLATES:
        v1_bytes = (API_V1_DIR / name).read_bytes()
        static_bytes = (STATIC_DIR / name).read_bytes()
        assert v1_bytes == static_bytes, f"Dual-served parity mismatch: {name}"
        assert not EXTERNAL_CDN_RE.search(v1_bytes.decode("utf-8")), f"External CDN detected in {name}"

    # 3. Verify PR #104 DOM markers on GET /companion
    comp_resp = client.get("/companion")
    assert comp_resp.status_code == 200
    html = comp_resp.text
    for marker in (
        'id="campusVoiceSwitcher"',
        'id="voicePillMaya"',
        'id="voicePillMarcus"',
        'class="toolbar-row-a"',
        'class="toolbar-row-b"',
        'id="toggleOrientationBtn"',
        'id="walkthroughLibrarySection"',
        'id="walkthroughTheaterModal"',
        'id="theaterStage"',
        'id="theaterHotspotBtn"',
        'id="closeTheaterBtn"',
    ):
        assert marker in html, f"Missing PR #104 marker {marker} in /companion"
