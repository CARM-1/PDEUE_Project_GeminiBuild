"""PR #113: Tidy-Tree 1-Tier Expansion, Smooth Viewport Auto-Center, Readable 0.65 Highlight Contrast,
Root-Focus Non-Dimming Guard, Auto-Clear Controls & Parity Unit Tests."""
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


def test_pr113_viewport_focus_one_tier_expansion_and_contrast_markers() -> None:
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")

    # 1. Readable 0.65 dimmed opacity floor (0.35 permanently removed from lineage-highlight-mode CSS)
    assert "opacity: 0.65;" in tree_html
    assert "opacity: 0.35;" not in tree_html

    # 2. 1-tier House expansion + explicit fullTreeExpandAll separation + smooth viewport auto-center
    for token in (
        "fullTreeExpandAll: false",
        "function centerViewportOnBranch(",
        "houseRootCardByCode",
        "activeRootCardIds",
        "isActiveRootCard",
        "node.depth === 1 && houseCode.startsWith('HOUSE-')",
        "TREE_STATE.fullTreeExpandAll = Boolean(expand);",
        "centerViewportOnBranch(rootCardId",
        "centerViewportOnBranch(cardId",
    ):
        assert token in tree_html, f"Missing PR #113 viewport/expansion/root-guard token: {token}"

    # 3. Compact horizontal spacing preserved alongside PR #112 tidy-tree & orthogonal connectors
    for token in (
        "const SIBLING_GAP_X = 14;",
        "const HOUSE_BAND_GAP_X = 16;",
        "function buildStrictHierarchy(",
        "function measureSubtreeWidth(",
        "function placeSubtree(",
        "'data-connector-style': 'orthogonal-bus'",
    ):
        assert token in tree_html, f"Missing PR #113 compact tidy-tree token: {token}"

    # 4. Auto-clear highlight invoked across viewport, studio, house chip, and branch controls
    assert tree_html.count("clearLineageTrackHighlight();") >= 12


def test_pr113_template_parity_crests_cdn_copy_airgap_and_portal_discovery() -> None:
    for fname in ALL_12_HTML_TEMPLATES:
        api_path = API_V1_DIR / fname
        static_path = STATIC_DIR / fname
        api_bytes = api_path.read_bytes()
        assert api_bytes == static_path.read_bytes(), f"Template parity drift: {fname}"
        txt = api_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(txt), f"External CDN tag detected in {fname}"
        assert not DISALLOWED_COPY_RE.search(txt), f"Disallowed copy token in {fname}"
        assert "carmichael_crest.jpg" in txt and "mccormick_crest.jpg" in txt

    # PR #110 /companion flashing transport cues & PR #107 Marcus default preserved
    companion_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    for token in (".transport-pulse-play", ".transport-pulse-pause", "studio:mentor_m_aa"):
        assert token in companion_html, f"Missing preserved /companion token: {token}"

    # Financial air-gap AST check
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

    # Portal Discovery parity passes with 0 undocumented controls
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal Discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []


def test_pr113_rollback_anchor_intact() -> None:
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
