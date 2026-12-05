"""PR #109 Unit & Hygiene Verification:
1. Caddy Family Tree API route on `narratixai.org` (`/api/v1/community/heritage/tree*` &
   `/api/v1/community/heritage/tree/*`) while preserving every financial air-gap rule
   (zero exposure of `/api/v1/dashboard*`, `/api/v1/member*`, `/api/v1/advisor*`, `/api/v1/admin*`).
2. Permanent `.jpg` heraldic crest lockup across all 12 dual-served HTML templates
   (`backend/app/api/v1/*.html` and `backend/app/static/*.html`, byte-for-byte identical),
   `/admin/tech`, `narratixai.net` (`deploy/caddy/ifas_airgap/index.html` with zero inline
   shield `<svg>` and zero PDEUE proxy), `lineage_router.py`, `social_plane_router.py`, and
   `heritage_community_service.py` (including legacy `.svg` -> `.jpg` DB upgrade).
3. Unified Onboarding Theater strict 1-to-1 sync, `resetAudioElement` / `currentTime=0`,
   decluttered `#campusInfoDrawer`, interactive hold-and-resume (`waitForInteraction:true`),
   PR #107 Marcus default (`studio:mentor_m_aa`), PR #102 copy hygiene lock (`\\bcalm(?:ly)?\\b` == 0),
   zero external CDNs, and `portal_discovery` parity PASS (0 undocumented controls).
"""
from __future__ import annotations

import pathlib
import re

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.domain.heritage_community_service import (
    CRESTS_STATIC_DIR,
    HOUSE_HERALDRY_META,
    HeritageCommunityService,
    _prefer_raster_crest_path,
)
from app.db.models import HeritageHouseProfileModel, HeritageSurnameRecordModel
from app.db.session import Base
from app.main import app
from app.portal_discovery import audit_ui_lexicon_curriculum_parity, generate_inventory

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
CADDYFILE_PATH = REPO_ROOT / "deploy" / "caddy" / "Caddyfile"
IFAS_INDEX_PATH = REPO_ROOT / "deploy" / "caddy" / "ifas_airgap" / "index.html"
IFAS_CRESTS_DIR = REPO_ROOT / "deploy" / "caddy" / "ifas_airgap" / "crests"

CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)=["']https?://""",
    re.IGNORECASE,
)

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

client = TestClient(app)


def _extract_caddy_site_block(caddyfile_text: str, host: str) -> str:
    pattern = re.compile(rf"(?m)^{re.escape(host)}\s*\{{")
    match = pattern.search(caddyfile_text)
    assert match is not None, f"Missing top-level Caddy site block for {host}"
    start = match.start()
    depth = 0
    for idx in range(match.end() - 1, len(caddyfile_text)):
        ch = caddyfile_text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return caddyfile_text[start : idx + 1]
    raise AssertionError(f"Unbalanced braces in Caddyfile site block for {host}")


def test_pr109_caddyfile_exposes_family_tree_api_and_preserves_financial_airgap() -> None:
    text = CADDYFILE_PATH.read_text(encoding="utf-8")
    org_block = _extract_caddy_site_block(text, "narratixai.org")

    allowed_match = re.search(r"@social_allowed\s*\{([^}]*)\}", org_block, re.DOTALL)
    blocked_match = re.search(r"@social_blocked\s*\{([^}]*)\}", org_block, re.DOTALL)
    assert allowed_match is not None, "Missing @social_allowed in narratixai.org"
    assert blocked_match is not None, "Missing @social_blocked in narratixai.org"

    allowed_paths = allowed_match.group(1)
    blocked_paths = blocked_match.group(1)

    # Family Tree UI & API routes explicitly allowed on Family Social Plane
    assert "/community/*" in allowed_paths
    assert "/api/v1/community/heritage/tree*" in allowed_paths
    assert "/api/v1/community/heritage/tree/*" in allowed_paths
    assert "reverse_proxy pdeue-paper-api:8000" in org_block

    # Every financial/admin route remains strictly blocked and NEVER in @social_allowed
    for forbidden in (
        "/dashboard",
        "/member",
        "/advisor",
        "/admin",
        "/api/v1/dashboard",
        "/api/v1/member",
        "/api/v1/advisor",
        "/api/v1/admin",
        "/api/v1/ledger",
        "/api/v1/accounting",
    ):
        assert forbidden in blocked_paths, f"Missing {forbidden} in @social_blocked on narratixai.org"
        assert forbidden not in allowed_paths, f"Forbidden financial route {forbidden} leaked into @social_allowed"

    # narratixai.net serves static twin .jpg crests from /srv/ifas with ZERO PDEUE reverse_proxy
    net_block = _extract_caddy_site_block(text, "narratixai.net")
    assert "reverse_proxy" not in net_block
    assert "pdeue-paper-api" not in net_block
    assert "/crests/carmichael_crest.jpg" in net_block
    assert "/crests/mccormick_crest.jpg" in net_block
    assert "file_server" in net_block


def test_pr109_permanent_jpg_crest_lockup_across_all_12_portals_ifas_and_heritage_service(tmp_path: pathlib.Path) -> None:
    jpg_stems = {p.stem for p in CRESTS_STATIC_DIR.glob("*.jpg")}
    assert "carmichael_crest" in jpg_stems
    assert "mccormick_crest" in jpg_stems
    assert "carmichael_achievement" in jpg_stems
    assert "mccormick_achievement" in jpg_stems
    for hid in range(2, 13):
        assert f"house_{hid:02d}_mccormick_bordure" in jpg_stems

    # 1. All 12 dual-served HTML templates: byte-for-byte parity, zero CDN, twin .jpg crests, zero legacy SVG shield
    for name in TWELVE_PORTAL_TEMPLATES:
        v1_path = API_V1_DIR / name
        st_path = STATIC_DIR / name
        v1_bytes = v1_path.read_bytes()
        st_bytes = st_path.read_bytes()
        assert v1_bytes == st_bytes, f"Dual-served HTML parity mismatch: {name}"
        html = v1_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(html), f"External CDN detected in {name}"
        assert 'aria-label="Carmichael-McCormick Institutional Shield"' not in html, (
            f"Legacy inline shield SVG still present in {name}"
        )
        assert "/static/assets/crests/carmichael_crest.jpg" in html, f"Missing carmichael_crest.jpg in {name}"
        assert "/static/assets/crests/mccormick_crest.jpg" in html, f"Missing mccormick_crest.jpg in {name}"
        for stem in jpg_stems:
            assert f"/static/assets/crests/{stem}.svg" not in html, (
                f"Template {name} still references legacy {stem}.svg instead of {stem}.jpg"
            )

    # 2. Live /admin/tech route serves .jpg crests with zero inline shield SVG
    tech_resp = client.get("/admin/tech")
    assert tech_resp.status_code == 200
    assert "/static/assets/crests/carmichael_crest.jpg" in tech_resp.text
    assert "/static/assets/crests/mccormick_crest.jpg" in tech_resp.text
    assert 'aria-label="Carmichael-McCormick Institutional Shield"' not in tech_resp.text

    # 3. narratixai.net IFAS air-gap page uses twin .jpg crests with zero legacy inline SVG shield & zero CDN
    ifas_html = IFAS_INDEX_PATH.read_text(encoding="utf-8")
    assert 'aria-label="Carmichael-McCormick Institutional Shield"' not in ifas_html
    assert "<svg" not in ifas_html.lower()
    assert "/crests/carmichael_crest.jpg" in ifas_html
    assert "/crests/mccormick_crest.jpg" in ifas_html
    assert not EXTERNAL_CDN_RE.search(ifas_html)
    assert (IFAS_CRESTS_DIR / "carmichael_crest.jpg").is_file()
    assert (IFAS_CRESTS_DIR / "mccormick_crest.jpg").is_file()

    # 4. Server-rendered router templates (lineage_router.py & social_plane_router.py) use .jpg header crests
    for router_name in ("lineage_router.py", "social_plane_router.py"):
        src = (API_V1_DIR / router_name).read_text(encoding="utf-8")
        assert "/static/assets/crests/carmichael_crest.jpg" in src, f"Missing .jpg crest in {router_name}"
        assert "/static/assets/crests/mccormick_crest.jpg" in src, f"Missing .jpg crest in {router_name}"
        assert "/static/assets/crests/carmichael_crest.svg" not in src, f"Legacy .svg crest in {router_name}"
        assert "/static/assets/crests/mccormick_crest.svg" not in src, f"Legacy .svg crest in {router_name}"

    # 5. heritage_community_service.py resolves every crest stem with a .jpg on disk to .jpg
    for hid, meta in HOUSE_HERALDRY_META.items():
        assert meta["emblem_asset_path"].endswith(".jpg"), f"House {hid} emblem must resolve to .jpg"
        assert meta["achievement_asset_path"].endswith(".jpg"), f"House {hid} achievement must resolve to .jpg"

    assert _prefer_raster_crest_path("/static/assets/crests/carmichael_crest.svg") == "/static/assets/crests/carmichael_crest.jpg"
    assert _prefer_raster_crest_path("/static/assets/crests/house_03_mccormick_bordure.svg") == "/static/assets/crests/house_03_mccormick_bordure.jpg"
    assert _prefer_raster_crest_path("/static/assets/crests/allied_crest_frame.svg") == "/static/assets/crests/allied_crest_frame.svg"

    # Legacy SQLite DB seeded with .svg rows upgrades idempotently to .jpg on restart
    db_file = tmp_path / "legacy_svg_crests.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    svc = HeritageCommunityService(session_factory=SessionLocal, bind_engine=engine)

    with SessionLocal() as db:
        h3 = db.get(HeritageHouseProfileModel, 3)
        assert h3 is not None
        h3.crest_asset_path = "/static/assets/crests/house_03_mccormick_bordure.svg"
        s_mcc = db.get(HeritageSurnameRecordModel, "mccormick")
        assert s_mcc is not None
        s_mcc.crest_asset_path = "/static/assets/crests/mccormick_crest.svg"
        db.commit()

    # Re-initializing service migrates legacy .svg rows to .jpg cleanly
    svc_reloaded = HeritageCommunityService(session_factory=SessionLocal, bind_engine=engine)
    assert svc_reloaded.get_house_history(3)["crest_asset_path"] == "/static/assets/crests/house_03_mccormick_bordure.jpg"
    assert svc_reloaded.get_surname_history("mccormick")["crest_asset_path"] == "/static/assets/crests/mccormick_crest.jpg"


def test_pr109_companion_sync_interactive_hold_copy_hygiene_and_portal_discovery() -> None:
    comp_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")

    # Audio reset, 0.0s start enforcement, 1-to-1 sync telemetry, decluttered header, interactive hold-and-resume
    for marker in (
        "function resetAudioElement(audioEl)",
        "onboardingAudio.currentTime=0",
        "function buildOnboardingStepTelemetry(",
        "getOnboardingTelemetry:()=>",
        'id="campusInfoDrawer"',
        "waitForInteraction:true",
        "function startInteractiveHold(opts)",
        "👆 Adjust the Risk Dial to continue",
        "👆 Click Simulate Loss in SCMA-Bo to continue",
        "Skip / Continue ➔",
        "const DEFAULT_GUIDE_VOICE='studio:mentor_m_aa';",
    ):
        assert marker in comp_html, f"Missing PR #109 companion marker: {marker}"

    # Zero disallowed `\bcalm(?:ly)?\b` matches across all 12 dual-served HTMLs, IFAS page, and docs
    paths_to_audit = [
        *(API_V1_DIR / name for name in TWELVE_PORTAL_TEMPLATES),
        *(STATIC_DIR / name for name in TWELVE_PORTAL_TEMPLATES),
        IFAS_INDEX_PATH,
        REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md",
        REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md",
    ]
    for path in paths_to_audit:
        text = path.read_text(encoding="utf-8")
        matches = [
            f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}"
            for lineno, line in enumerate(text.splitlines(), start=1)
            if CALM_WORD_RE.search(line)
        ]
        assert matches == [], "Disallowed wording found:\n" + "\n".join(matches)

    # Portal discovery parity PASS & exact inventory match
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []
    assert generate_inventory(REPO_ROOT) == (REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md").read_text(
        encoding="utf-8"
    )
