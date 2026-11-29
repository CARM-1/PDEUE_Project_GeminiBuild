"""PR #107 Unit & Hygiene Verification:
1. Marcus (`studio:mentor_m_aa`) is the default onboarding voice on GET /companion.
2. Initial hydration does NOT write localStorage until the user manually changes
   `#voiceSelect` or clicks a Studio Mentor voice switcher pill.
3. Highlighted Studio Mentor selector markup (`#studioMentorSelector`, `#voiceSelectLabel`,
   `#voiceSelect`, `#activeVoicePill`, `#campusActiveVoicePill`, `#theaterHeaderActiveVoicePill`)
   and high-contrast accent border/glow CSS are present.
4. 12/12 dual-served HTML templates remain byte-for-byte identical, zero external CDNs,
   copy hygiene lock (`\\bcalm(?:ly)?\\b` == 0), and portal discovery parity PASS.
"""
from __future__ import annotations

import pathlib
import re

from fastapi.testclient import TestClient

from app.main import app
from app.portal_discovery import audit_ui_lexicon_curriculum_parity, generate_inventory

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"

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


def test_pr107_companion_defaults_to_marcus_and_highlights_studio_mentor_selector() -> None:
    resp = client.get("/companion")
    assert resp.status_code == 200
    html = resp.text

    # 1. Marcus is the default onboarding voice in HTML & JS
    assert "const DEFAULT_GUIDE_VOICE='studio:mentor_m_aa';" in html
    assert '<option value="studio:mentor_m_aa" selected>Studio Mentor: Marcus' in html
    assert 'id="voicePillMarcus" type="button" class="voice-pill active" data-voice="studio:mentor_m_aa" aria-pressed="true"' in html
    assert 'id="voicePillMaya" type="button" class="voice-pill" data-voice="studio:mentor_f_aa" aria-pressed="false"' in html
    assert 'id="theaterVoicePillMarcus" type="button" class="voice-pill active" data-voice="studio:mentor_m_aa" aria-pressed="true"' in html
    assert 'id="theaterVoicePillMaya" type="button" class="voice-pill" data-voice="studio:mentor_f_aa" aria-pressed="false"' in html

    # 2. Highlighted Studio Mentor selector wrapper, badge/label, and active-voice pills
    for marker in (
        'id="studioMentorSelector"',
        'class="studio-mentor-control"',
        'id="voiceSelectLabel"',
        'class="studio-mentor-label"',
        'id="voiceSelect"',
        'id="activeVoicePill"',
        'id="campusActiveVoicePill"',
        'id="theaterHeaderActiveVoicePill"',
        'Active: Marcus',
        '.studio-mentor-control{',
        '.studio-mentor-label{',
        '.active-voice-pill{',
    ):
        assert marker in html, f"Missing PR #107 Studio Mentor highlight marker: {marker}"

    # 3. Verify applyInitialGuideVoice does NOT write to localStorage
    init_match = re.search(r"function applyInitialGuideVoice\(\)\{[\s\S]*?\n\}", html)
    assert init_match is not None, "Missing applyInitialGuideVoice() helper"
    init_body = init_match.group(0)
    assert "writeStoredGuideVoice" not in init_body
    assert "localStorage.setItem" not in init_body

    # 4. Verify manual change paths DO call writeStoredGuideVoice
    assert "voiceSelect.addEventListener('change',()=>{\n  pendingStoredVoice='';\n  writeStoredGuideVoice(voiceSelect.value);" in html
    assert "if(shouldPersist){\n    writeStoredGuideVoice(nextVal);\n  }" in html


def test_pr107_parity_zero_cdn_copy_hygiene_and_portal_discovery() -> None:
    # 12/12 dual-served HTML byte-for-byte parity & zero external CDNs
    for name in TWELVE_PORTAL_TEMPLATES:
        v1_bytes = (API_V1_DIR / name).read_bytes()
        static_bytes = (STATIC_DIR / name).read_bytes()
        assert v1_bytes == static_bytes, f"Dual-served parity mismatch: {name}"
        assert not EXTERNAL_CDN_RE.search(v1_bytes.decode("utf-8")), f"External CDN detected in {name}"

    # Copy hygiene lock on modified files
    for path in (
        API_V1_DIR / "companion.html",
        STATIC_DIR / "companion.html",
        REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md",
        REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md",
    ):
        text = path.read_text(encoding="utf-8")
        matches = [
            f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}"
            for lineno, line in enumerate(text.splitlines(), start=1)
            if CALM_WORD_RE.search(line)
        ]
        assert matches == [], "Disallowed wording found:\n" + "\n".join(matches)

    # Portal discovery audit & inventory parity
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []
    assert generate_inventory(REPO_ROOT) == (REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md").read_text(
        encoding="utf-8"
    )
