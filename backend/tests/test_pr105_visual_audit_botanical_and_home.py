"""PR #105 Unit & Static Contract Verification Suite:
1. Illustrated 5-Generation Botanical Family Tree SVG structure, symmetrical canopy
   5-generation cap, 1-click `Continue Branch →` drill-down, and US Letter / A4
   botanical forest-green `@media print` stylesheet.
2. `/home` & crowded portal headers vertical status-stack layout markers (`240px`–`280px`
   vertical stack on desktop, full-width stack on mobile, mobile flex-basis void fix).
3. `backend/scripts/build_companion_audio.py` default Marcus (`mentor_m_aa`) Deepgram
   model updated to `aura-2-jupiter-en` (Stage 2/3 prep, zero `.mp3` mutations).
4. PR #102 copy hygiene lock (`0` disallowed phrasing), AST social-plane financial
   air-gap, zero external CDNs, 12/12 byte-for-byte HTML parity, `docs/UI_REFACTOR_PLAN.md`
   12-portal coverage, and Portal Discovery parity gate.
"""
from __future__ import annotations

import ast
import pathlib
import re
import sys
from typing import List

import httpx
import pytest

from app.portal_discovery import audit_ui_lexicon_curriculum_parity, generate_inventory

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
DOCS_DIR = REPO_ROOT / "docs"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts import build_companion_audio as audio_builder  # noqa: E402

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

TWELVE_PORTAL_ROUTES = (
    "/home",
    "/login",
    "/activate",
    "/member",
    "/community",
    "/community/heritage",
    "/community/heritage/tree",
    "/companion",
    "/advisor",
    "/admin/tech",
    "/lineage/house/1",
    "/dashboard",
)

FORBIDDEN_FINANCIAL_MODULES_AND_SYMBOLS = frozenset(
    {
        "CapitalLedger",
        "TwoTierRiskEnvelope",
        "AutonomousScanWorker",
        "CredentialBroker",
        "kalshi_adapter",
        "polymarket_adapter",
        "venue_router",
        "maker_execution_engine",
        "fleet_engine",
    }
)

DISALLOWED_COPY_RE = re.compile(r"\bc" + r"alm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)\s*=\s*["']https?://""",
    re.IGNORECASE,
)


def test_pr105_illustrated_5gen_botanical_tree_svg_and_print_contracts() -> None:
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")

    # Illustrated tree backdrop (roots, trunk, boughs, foliage, leaves)
    for token in (
        "botanicalIllustrationLayer",
        "drawBotanicalHeirloomBackdrop",
        "appendBotanicalLeafSprig",
        "'data-botanical-part': 'roots'",
        "'data-botanical-part': 'trunk'",
        "'data-botanical-part': 'boughs'",
        "'data-botanical-part': 'foliage'",
        "'data-botanical-part': 'leaf'",
        "botanical-foliage-cloud",
        "botanical-trunk-art",
        "botanical-roots-art",
        "botanical-bough-art",
    ):
        assert token in tree_html, f"Missing illustrated botanical SVG token: {token}"

    # Symmetrical 5-generation focus window cap & 1-click Continue Branch drill-down
    for token in (
        "MAX_BOTANICAL_DEPTH = 4",
        "leftBranches",
        "rightBranches",
        "data-botanical-depth",
        "data-botanical-side",
        "data-continue-branch-id",
        "Continue Branch →",
        'id="botanicalFocusWindowPill"',
    ):
        assert token in tree_html, f"Missing 5-gen botanical layout token: {token}"

    # US Letter / A4 crisp botanical forest-green print styling
    assert "@media print" in tree_html
    assert "size: letter landscape" in tree_html
    assert "#1B4332" in tree_html
    assert "#2D6A4F" in tree_html
    assert "[data-continue-branch-id]" in tree_html

    # Preserved PR #103 modes and controls
    for mode_id in (
        'id="viewModeTreeBtn"',
        'id="viewModeBotanicalBtn"',
        'id="viewModeTableBtn"',
        'id="viewModeDirectoryBtn"',
        'id="openTreeStudioBtn"',
        'id="drawerSpinOffBranchBtn"',
    ):
        assert mode_id in tree_html


def test_pr105_home_and_crowded_portal_vertical_status_stack_markers() -> None:
    home_html = (API_V1_DIR / "home.html").read_text(encoding="utf-8")
    for token in (
        'class="portal-header-row3 has-status-stack home-header-row"',
        'id="homeStatusStack"',
        "portal-status-stack",
        "home-status-stack",
        "flex-direction: column;",
        "align-items: stretch;",
        "min-width: 240px;",
        "max-width: 280px;",
        "gap: 8px;",
        "Welcome to the Carmichael / McCormick Family Hub",
    ):
        assert token in home_html, f"Missing /home vertical status-stack token: {token}"

    # Shared senior_a11y.css vertical status-stack and mobile flex reset
    a11y_css = (STATIC_DIR / "css" / "senior_a11y.css").read_text(encoding="utf-8")
    for token in (
        ".portal-header-row3.has-status-stack",
        ".portal-action-strip.portal-status-stack",
        "min-width: 240px;",
        "max-width: 280px;",
        "flex: 0 1 auto;",
    ):
        assert token in a11y_css, f"Missing senior_a11y.css layout token: {token}"

    # Crowded headers remediated from the 12-portal audit
    for fname in ("tech.html", "community.html", "heritage.html", "heritage_tree.html"):
        html = (API_V1_DIR / fname).read_text(encoding="utf-8")
        assert "has-status-stack" in html, f"{fname} missing has-status-stack"
        assert "portal-status-stack" in html, f"{fname} missing portal-status-stack"

    # Advisor mobile void fix
    advisor_html = (API_V1_DIR / "advisor.html").read_text(encoding="utf-8")
    assert ".hero .portal-title-block{flex:0 1 auto;width:100%}" in advisor_html


def test_pr105_marcus_default_deepgram_model_is_aura_2_jupiter_en(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marcus = audio_builder.VOICE_BY_ID["mentor_m_aa"]
    assert marcus.deepgram_default_model == "aura-2-jupiter-en"
    assert audio_builder.VOICE_BY_ID["mentor_f_aa"].deepgram_default_model == "aura-2-thalia-en"

    # Verify DeepgramTTSProvider actually resolves mentor_m_aa to aura-2-jupiter-en
    fake_mp3 = audio_builder.build_mock_mp3_bytes(duration_seconds=1.2)
    calls: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=fake_mp3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg_pr105_unit_test_only")
    monkeypatch.delenv("DEEPGRAM_VOICE_MODEL_MALE", raising=False)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = audio_builder.DeepgramTTSProvider(http_client=client, sleep_fn=lambda _s: None)
    assert provider.model_for_voice(marcus) == "aura-2-jupiter-en"

    summary = audio_builder.build_companion_audio(
        provider=provider,
        output_dir=tmp_path,
        voice_ids=["mentor_m_aa"],
        only_beat_ids=["ch0_orientation"],
    )
    assert summary["synthesized_count"] == 1
    assert len(calls) == 1
    assert calls[0].url.params.get("model") == "aura-2-jupiter-en"


def test_pr105_refactor_plan_copy_hygiene_airgap_zero_cdn_12_portal_parity_and_discovery() -> None:
    # 1. docs/UI_REFACTOR_PLAN.md documents all 12 portals
    plan_path = DOCS_DIR / "UI_REFACTOR_PLAN.md"
    assert plan_path.is_file(), "docs/UI_REFACTOR_PLAN.md must exist"
    plan_text = plan_path.read_text(encoding="utf-8")
    for route in TWELVE_PORTAL_ROUTES:
        assert route in plan_text, f"UI_REFACTOR_PLAN.md missing portal route {route}"
    assert DISALLOWED_COPY_RE.search(plan_text) is None, "Disallowed copy in UI_REFACTOR_PLAN.md"

    # 2. AST Social-Plane Financial Air-Gap check
    for path in (
        BACKEND_DIR / "app" / "domain" / "family_tree_service.py",
        BACKEND_DIR / "app" / "domain" / "heritage_community_service.py",
        BACKEND_DIR / "app" / "api" / "v1" / "social_plane_router.py",
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.update(alias.name.split("."))
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.update(node.module.split("."))
                for alias in node.names:
                    imported.add(alias.name)
        leaked = imported & FORBIDDEN_FINANCIAL_MODULES_AND_SYMBOLS
        assert not leaked, f"Financial import leaked into {path.name}: {leaked}"

    # 3. 12/12 dual-served HTML byte-for-byte parity, zero external CDNs, and PR #102 copy lock
    for filename in TWELVE_PORTAL_TEMPLATES:
        api_path = API_V1_DIR / filename
        static_path = STATIC_DIR / filename
        assert api_path.is_file() and static_path.is_file()
        api_bytes = api_path.read_bytes()
        static_bytes = static_path.read_bytes()
        assert api_bytes == static_bytes, f"Byte-for-byte drift on {filename}"
        html_text = api_bytes.decode("utf-8")
        assert EXTERNAL_CDN_RE.search(html_text) is None, f"External CDN tag in {filename}"
        assert DISALLOWED_COPY_RE.search(html_text) is None, f"Disallowed copy in {filename}"

    for extra_path in (
        STATIC_DIR / "css" / "senior_a11y.css",
        BACKEND_DIR / "scripts" / "build_companion_audio.py",
        DOCS_DIR / "PDEUE_MASTER_CHECKLIST.md",
    ):
        assert DISALLOWED_COPY_RE.search(extra_path.read_text(encoding="utf-8")) is None, (
            f"Disallowed copy in {extra_path.name}"
        )

    # 4. Portal Discovery inventory parity PASS
    report = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert report["passed"] is True, f"Portal Discovery parity failed: {report}"
    assert report["undocumented_controls"] == []
    assert generate_inventory(REPO_ROOT) == (
        DOCS_DIR / "PORTAL_COMPONENT_INVENTORY.md"
    ).read_text(encoding="utf-8")
