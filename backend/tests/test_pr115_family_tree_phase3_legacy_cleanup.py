"""PR #115: Phase 3 Family Tree Legacy Dual-Trunk & Wrapped-Grid Cleanup,
Temporary Rollback Anchor Retirement (E23) & System-Wide Parity Verification."""
from __future__ import annotations

import ast
import pathlib
import re
import subprocess

from app.portal_discovery import audit_ui_lexicon_curriculum_parity

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"

ALL_12_HTML_TEMPLATES = (
    "login.html",
    "activate.html",
    "home.html",
    "dashboard.html",
    "member.html",
    "tech.html",
    "advisor.html",
    "lineage_house.html",
    "community.html",
    "heritage.html",
    "heritage_tree.html",
    "companion.html",
)

DISALLOWED_COPY_RE = re.compile(r"\bc" + r"alm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)\s*=\s*["']https?://""",
    re.IGNORECASE,
)

RETIRED_ROLLBACK_TAG = "baseline/tree-pre-patrilineal-pr109"
ARCHIVED_PRE_PATRILINEAL_COMMIT = "d163c52aa190fbab8fd501cd2a15d3a3d5116894"


def test_pr115_zero_legacy_dual_trunk_or_wrapped_grid_markers_and_active_features_preserved() -> None:
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")
    family_svc = (BACKEND_DIR / "app" / "domain" / "family_tree_service.py").read_text(encoding="utf-8")
    heritage_svc = (BACKEND_DIR / "app" / "domain" / "heritage_community_service.py").read_text(encoding="utf-8")

    # 1. Zero leftover legacy dual-trunk, pre-PR #111 directory spouse-chip, or wrapped-grid markers in heritage_tree.html
    for dead_token in (
        # Pre-PR #112 wrapped-grid layout artifacts
        "MAX_CARDS_PER_HOUSE_ROW",
        "MAX_CARDS_PER_REF_ROW",
        "MAX_SUB_ROW",
        "allHousesCollapsed",
        "grid_drop",
        # Phase 3 swept legacy dual-trunk / pre-PR #111 artifacts
        ".dir-spouse-row",
        ".dir-spouse-chip",
        ".panel-card",
        ".view-switcher-hint",
        ".studio-launch-hint",
        "companionRoots",
        "ownerCardByPersonId",
        "Ola & William",
    ):
        assert dead_token not in tree_html, f"Legacy dual-trunk or wrapped-grid marker still present in heritage_tree.html: {dead_token}"

    # 2. Zero leftover maternal-first 'Ola & William' strings or unused regexes in heritage Python services
    assert "Ola & William" not in family_svc
    assert "Ola & William" not in heritage_svc
    assert "_SCRIPT_BLOCK_RE" not in heritage_svc
    assert "_HTML_TAG_RE" not in heritage_svc

    # 3. Active PR #111 + PR #112 + PR #113 single-trunk tidy-tree markers preserved 100%
    for active_token in (
        "data-founding-household",
        "data-house01-unified",
        "data-maternal-bridge-btn",
        "data-single-trunk-line",
        "data-extended-trunk-line",
        "function buildStrictHierarchy(",
        "function measureSubtreeWidth(",
        "function placeSubtree(",
        "'data-connector-style': 'orthogonal-bus'",
        "function computeSpousePillLayout(",
        "function computeClassicCardGeometry(",
        "function centerViewportOnBranch(",
        "opacity: 0.65;",
        "fullTreeExpandAll: false",
        "activeRootCardIds",
        "isActiveRootCard",
    ):
        assert active_token in tree_html, f"Missing active Family Tree marker in heritage_tree.html: {active_token}"


def test_pr115_e23_checklist_records_phase3_cleanup_and_retired_rollback_anchor() -> None:
    checklist_text = (REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md").read_text(encoding="utf-8")

    # 1. E23 entry records Phase 3 cleanup, formal tag retirement, and read-only archival commit SHA
    e23_lines = [line for line in checklist_text.splitlines() if "**E23**" in line]
    assert len(e23_lines) == 1, "Expected exactly one E23 checklist line in docs/PDEUE_MASTER_CHECKLIST.md"
    e23_line = e23_lines[0]
    assert e23_line.startswith("- [x] **E23**")
    assert "PR #115" in e23_line
    assert "Phase 3" in e23_line
    assert RETIRED_ROLLBACK_TAG in e23_line
    assert ARCHIVED_PRE_PATRILINEAL_COMMIT in e23_line
    assert "retired" in e23_line.lower()

    # 2. Temporary local rollback tag is retired (removed from active local tags)
    if (REPO_ROOT / ".git").exists():
        tag_check = subprocess.run(
            ["git", "tag", "-l", RETIRED_ROLLBACK_TAG],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert tag_check.returncode == 0
        assert tag_check.stdout.strip() == "", (
            f"Temporary rollback tag {RETIRED_ROLLBACK_TAG} must be retired locally"
        )


def test_pr115_12_of_12_html_parity_jpg_crests_zero_cdn_copy_hygiene_airgap_and_portal_discovery() -> None:
    # 1. 12/12 byte-for-byte HTML parity, permanent .jpg crests, zero external CDNs, PR #102 copy hygiene
    for fname in ALL_12_HTML_TEMPLATES:
        api_path = API_V1_DIR / fname
        static_path = STATIC_DIR / fname
        api_bytes = api_path.read_bytes()
        assert api_bytes == static_path.read_bytes(), f"Dual-served template parity drift: {fname}"
        txt = api_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(txt), f"External CDN tag detected in {fname}"
        assert not DISALLOWED_COPY_RE.search(txt), f"Disallowed copy token in {fname}"
        assert "carmichael_crest.jpg" in txt and "mccormick_crest.jpg" in txt, f"Missing .jpg crests in {fname}"

    # 2. PR #114 Steward/Emergency drills, PR #110 transport cues & PR #107 Marcus default preserved on /companion
    companion_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    for token in (
        ".transport-pulse-play",
        ".transport-pulse-pause",
        "studio:mentor_m_aa",
        "data-launch-playbook-walkthrough",
        'id="theaterDecisionGroup"',
    ):
        assert token in companion_html, f"Missing preserved /companion marker: {token}"

    # 3. Copy hygiene & AST financial air-gap on heritage services
    forbidden_imports = {
        "accounting",
        "ledger",
        "waterfall",
        "ifas",
        "execution",
        "trading",
        "collector",
        "credential_broker",
    }
    for svc_path in (
        BACKEND_DIR / "app" / "domain" / "family_tree_service.py",
        BACKEND_DIR / "app" / "domain" / "heritage_community_service.py",
    ):
        src = svc_path.read_text(encoding="utf-8")
        assert not DISALLOWED_COPY_RE.search(src), f"Disallowed copy token in {svc_path.name}"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod_name = (
                    (node.module or "")
                    if isinstance(node, ast.ImportFrom)
                    else " ".join(a.name for a in node.names)
                ).lower()
                for bad in forbidden_imports:
                    assert bad not in mod_name, f"Financial air-gap violation in {svc_path.name}: {mod_name}"

    # 4. Portal Discovery UI-to-Lexicon-to-Curriculum parity passes with 0 undocumented controls
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal Discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []
