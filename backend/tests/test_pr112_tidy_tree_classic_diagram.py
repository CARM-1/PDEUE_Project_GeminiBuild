"""PR #112: Zero-Crossing Tidy-Tree Classic Diagram, Orthogonal Bus Connectors,
Branch-by-Branch Expand/Collapse, Gold Lineage Track Highlight, Wrapped Multi-Spouse Pills & Parity Tests."""
from __future__ import annotations

import ast
import pathlib
import re
import subprocess

from app.portal_discovery import audit_ui_lexicon_curriculum_parity

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
API_V1_DIR = REPO_ROOT / "backend" / "app" / "api" / "v1"
STATIC_DIR = REPO_ROOT / "backend" / "app" / "static"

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
EXPECTED_ROLLBACK_COMMIT = "d163c52aa190fbab8fd501cd2a15d3a3d5116894"


def test_pr112_tidy_tree_orthogonal_bus_highlight_and_wrapped_pills_markers() -> None:
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")

    # 1. Reingold-Tilford tidy-tree & orthogonal bus connector architecture present
    for token in (
        "function buildStrictHierarchy(",
        "function measureSubtreeWidth(",
        "function placeSubtree(",
        "'data-connector-style': 'orthogonal-bus'",
        "'data-connector-segment': 'stem'",
        "'data-connector-segment': 'crossbar'",
        "'data-connector-segment': 'tick'",
        "'data-connector-parent':",
        "'data-connector-child':",
        "data-single-trunk-line",
        "data-extended-trunk-line",
    ):
        assert token in tree_html, f"Missing PR #112 tidy-tree/orthogonal connector token: {token}"

    # 2. Legacy fixed 4-column wrapped grids removed from renderTreeSvg()
    for legacy_grid_token in (
        "MAX_CARDS_PER_HOUSE_ROW",
        "MAX_CARDS_PER_REF_ROW",
        "MAX_SUB_ROW",
        "allHousesCollapsed",
        "grid_drop",
    ):
        assert legacy_grid_token not in tree_html, f"Legacy wrapped grid token still present: {legacy_grid_token}"

    # 3. Branch-by-branch expand/collapse controls & Gold Lineage Track highlight hooks
    for token in (
        "function toggleClassicBranchNode(",
        "data-branch-toggle-id",
        "+ Expand (",
        "− Collapse",
        "function applyClassicLineageTrackHighlight(",
        "function clearLineageTrackHighlight(",
        "lineage-highlight-mode",
        "lineage-track-active",
        "treeHighlightLayer",
        "data-lineage-track-path",
        "opacity: 0.65;",
    ):
        assert token in tree_html, f"Missing PR #112 interactive expand/highlight token: {token}"

    # 4. Wrapped multi-spouse pill layout helpers & dynamic card geometry
    for token in (
        "function computeSpousePillLayout(",
        "function computeClassicCardGeometry(",
        "data-spouse-pill",
        "data-spouse-pill-row",
    ):
        assert token in tree_html, f"Missing PR #112 wrapped multi-spouse pill token: {token}"

    # 5. PR #111 single-trunk patrilineal markers preserved intact
    for token in (
        "data-founding-household",
        "data-house01-unified",
        "data-maternal-bridge-btn",
        "Maternal Bridge: Roderick & Dillie Gaddy ↗",
        'id="tableFilterAllBtn"',
        'id="tableFilterBloodlineBtn"',
    ):
        assert token in tree_html, f"Missing preserved PR #111 token: {token}"


def test_pr112_template_parity_crests_cdn_copy_airgap_and_portal_discovery() -> None:
    # 1. 12/12 byte-for-byte HTML parity, zero external CDNs, permanent .jpg crests, PR #102 copy hygiene
    for fname in ALL_12_HTML_TEMPLATES:
        api_path = API_V1_DIR / fname
        static_path = STATIC_DIR / fname
        api_bytes = api_path.read_bytes()
        assert api_bytes == static_path.read_bytes(), f"Template parity drift: {fname}"
        txt = api_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(txt), f"External CDN tag detected in {fname}"
        assert not DISALLOWED_COPY_RE.search(txt), f"Disallowed copy token in {fname}"
        assert "carmichael_crest.jpg" in txt and "mccormick_crest.jpg" in txt

    # 2. PR #110 /companion flashing transport cues & PR #107 Marcus default preserved
    companion_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    for token in (".transport-pulse-play", ".transport-pulse-pause", "studio:mentor_m_aa"):
        assert token in companion_html, f"Missing preserved /companion token: {token}"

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
        REPO_ROOT / "backend" / "app" / "domain" / "family_tree_service.py",
        REPO_ROOT / "backend" / "app" / "domain" / "heritage_community_service.py",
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

    # 4. Portal Discovery parity passes with 0 undocumented controls
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal Discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []


def test_pr112_pre_patrilineal_rollback_anchor_tag_intact() -> None:
    checklist_text = (REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md").read_text(encoding="utf-8")
    assert "baseline/tree-pre-patrilineal-pr109" in checklist_text
    assert EXPECTED_ROLLBACK_COMMIT in checklist_text

    if not (REPO_ROOT / ".git").exists():
        return
    tag_check = subprocess.run(
        ["git", "tag", "-l", "baseline/tree-pre-patrilineal-pr109"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if tag_check.returncode == 0 and tag_check.stdout.strip() == "baseline/tree-pre-patrilineal-pr109":
        res = subprocess.run(
            ["git", "rev-parse", "baseline/tree-pre-patrilineal-pr109^{commit}"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"Rollback anchor tag rev-parse failed: {res.stderr}"
        assert res.stdout.strip() == EXPECTED_ROLLBACK_COMMIT
