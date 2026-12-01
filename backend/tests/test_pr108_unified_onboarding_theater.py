"""PR #108 Unit & Hygiene Verification:
1. Unified Interactive Onboarding Theater (`#unifiedOnboardingModal`) chains existing baked
   Marcus/Maya audio tracks (zero new TTS) across Lesson 1 (Family Tree -> Family Hearth ->
   Personal Account), Natural Deep-Dive Jump-Off (`#onboardingJumpOffPanel` +
   `#onboardingExploreDeepDiveBtn` / `#onboardingContinueToLesson2Btn` + persistent
   `#returnToOnboardingBtn`), Lesson 2 (Chapters 0-6 + Deep-Dives), and Lesson 3
   (Plain-English Comprehension Check & Stewardship L1 Certification unlock).
2. Auto-centering (`scrollIntoView({ behavior: 'smooth', block: 'center' })`), pulsing
   gold-cyan `.beat-spotlight` beacon with visible "Look Here" badges, and 3-second
   comprehension pause (`COMPREHENSION_PAUSE_MS=3000`) with Continue Now + Wait-for-Me toggle.
3. Dedicated single-purpose transport controls (Pause/Resume, Replay -10s with VTT sync,
   Restart Step, Restart Full Onboarding with inline confirmation guard, Save & Exit +
   Resume persistence on `/companion` and `/home`).
4. Clarified layman copy (AI-governed 24/7 software, $25,000 FBO sweep + continuous tracking
   & downside exit protection + vesting policy placeholder, and Pay-It-Forward FSAP
   100% Principal + Variable Realized Pool Participation sponsor return).
5. PR #107 Marcus default preserved, 12/12 dual-served HTML parity, zero external CDNs,
   PR #102 copy hygiene lock (`\\bcalm(?:ly)?\\b` == 0), and portal discovery parity PASS.
"""
from __future__ import annotations

import json
import pathlib
import re

from fastapi.testclient import TestClient

from app.main import app
from app.portal_discovery import audit_ui_lexicon_curriculum_parity, generate_inventory

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
MANIFEST_PATH = STATIC_DIR / "media" / "companion" / "manifest.json"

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


def test_pr108_unified_onboarding_progression_and_existing_audio_clips() -> None:
    resp = client.get("/companion")
    assert resp.status_code == 200
    html = resp.text

    # 1. Unified Onboarding modal, persistent progress bar, Lesson 1 -> Jump-Off -> Lesson 2 -> Lesson 3
    for marker in (
        'id="startUnifiedOnboardingBtn"',
        'id="unifiedOnboardingModal"',
        'id="onboardingStageBadge"',
        'id="onboardingStageProgressTrack"',
        'id="onboardingStageProgressFill"',
        'id="onboardingJumpOffPanel"',
        'id="onboardingExploreDeepDiveBtn"',
        'id="onboardingContinueToLesson2Btn"',
        'id="returnToOnboardingBanner"',
        'id="returnToOnboardingBtn"',
        '← Return to Onboarding',
        'id="onboardingQuizPanel"',
        'id="onboardingOpenCertGateBtn"',
        "id:'ob_l1_tree'",
        "id:'ob_l1_hearth'",
        "id:'ob_l1_account'",
        "id:'ob_l1_jumpoff'",
        "id:'ob_l2_ch0'",
        "id:'ob_l2_ch4'",
        "id:'ob_l2_ch5'",
        "id:'ob_l3_cert'",
    ):
        assert marker in html, f"Missing Unified Onboarding Theater marker: {marker}"

    # Verify Lesson 1 order: Family Tree -> Family Hearth -> Personal Account -> Jump-Off -> Lesson 2 -> Lesson 3
    order = [
        "id:'ob_l1_tree'",
        "id:'ob_l1_hearth'",
        "id:'ob_l1_account'",
        "id:'ob_l1_jumpoff'",
        "id:'ob_l2_ch0'",
        "id:'ob_l3_cert'",
    ]
    positions = [html.index(tok) for tok in order]
    assert positions == sorted(positions), f"Onboarding progression out of order: {positions}"

    # Verify every audio clip referenced in UNIFIED_ONBOARDING_STEPS exists in manifest.json for Marcus & Maya
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    referenced_clips = re.findall(r"audioKind:'(walkthrough|campus)',\s*clipId:'([^']+)'", html)
    assert len(referenced_clips) >= 12
    for voice_id in ("mentor_m_aa", "mentor_f_aa"):
        campus_tracks = manifest["tracks"][voice_id]
        wt_tracks = manifest["walkthrough_tracks"][voice_id]
        for kind, clip_id in referenced_clips:
            pool = wt_tracks if kind == "walkthrough" else campus_tracks
            assert clip_id in pool, f"Missing baked {kind} track {clip_id} for {voice_id}"
            assert pool[clip_id]["mp3"].startswith("/static/media/companion/")


def test_pr108_spotlight_auto_center_comprehension_pause_and_transport_controls() -> None:
    resp = client.get("/companion")
    assert resp.status_code == 200
    html = resp.text

    for marker in (
        # Auto-centering & pulsing gold-cyan spotlight + Look Here badge
        "scrollIntoView({ behavior: 'smooth', block: 'center' })",
        "@keyframes spotlightBeaconPulse",
        "👀 Look Here",
        'id="theaterLookHereBadge"',
        'id="onboardingLookHereBadge"',
        # 3-second comprehension pause + Continue Now + Wait for Me
        "const COMPREHENSION_PAUSE_MS=3000;",
        'id="campusPauseBar"',
        'id="campusContinueNowBtn"',
        'id="campusWaitForMeToggle"',
        'id="theaterPauseBar"',
        'id="theaterContinueNowBtn"',
        'id="theaterWaitForMeToggle"',
        'id="onboardingPauseBar"',
        'id="onboardingContinueNowBtn"',
        'id="onboardingWaitForMeToggle"',
        'id="onboardingWaitForMeBarToggle"',
        "Wait for Me (Manual Next)",
        "Continue Now ➔",
        # Dedicated single-purpose transport controls & inline restart guard
        'id="onboardingPlayPauseBtn"',
        'id="onboardingRewind10Btn"',
        'id="onboardingRestartStepBtn"',
        'id="onboardingRestartFullBtn"',
        'id="onboardingRestartConfirmWrap"',
        'id="onboardingRestartConfirmYesBtn"',
        'id="onboardingRestartConfirmCancelBtn"',
        'id="onboardingSaveExitBtn"',
        'id="theaterRewind10Btn"',
        'id="theaterRestartStepBtn"',
        'id="campusRestartBeatBtn"',
        "syncVttCaptionAtCurrentTime",
        "ONBOARDING_STORAGE_KEY='pdeue_unified_onboarding_state'",
    ):
        assert marker in html, f"Missing PR #108 choreography/transport marker: {marker}"

    # Zero native alert() or confirm() dialogs (DESIGN_TOKENS.md / E5 compliance)
    assert "window.confirm(" not in html and "confirm(" not in html
    assert "window.alert(" not in html


def test_pr108_home_onboarding_cta_and_clarified_layman_copy() -> None:
    home_resp = client.get("/home")
    assert home_resp.status_code == 200
    home_html = home_resp.text

    for marker in (
        'id="homeOnboardingBanner"',
        'id="homeStartOnboardingBtn"',
        'href="/companion?onboarding=1"',
        "Start Guided Onboarding with Marcus",
        "pdeue_unified_onboarding_state",
        "Resume Onboarding (Step ",
        "Advanced Artificial Intelligence governed software monitors the markets and public events/news 24/7 up to the second, handles the math, and makes decisions",
    ):
        assert marker in home_html, f"Missing /home PR #108 marker: {marker}"

    comp_html = client.get("/companion").text
    for marker in (
        "Advanced Artificial Intelligence governed software monitors the markets and public events/news 24/7 up to the second, handles the math, and makes decisions",
        "separate bank account owned for the member's benefit",
        "re-deployable across prediction markets or broader financial markets with continuous tracking and automatic downside exit protection before thresholds are breached",
        "vesting release schedules for seeded accounts",
        "governed by the family's ratified vesting policy",
        "100% Principal + Variable Realized Pool Participation",
        'id="vestingPolicyPlaceholderCard"',
        'id="fsapSponsorIncentiveBox"',
    ):
        assert marker in comp_html, f"Missing clarified layman copy on /companion: {marker}"

    comm_html = client.get("/community").text
    assert "100% Principal + Variable Realized Pool Participation" in comm_html
    assert "ratified vesting policy" in comm_html


def test_pr108_marcus_default_parity_zero_cdn_copy_hygiene_and_discovery() -> None:
    # Preserve PR #107 Marcus default without writing localStorage on init
    comp_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    assert "const DEFAULT_GUIDE_VOICE='studio:mentor_m_aa';" in comp_html
    init_match = re.search(r"function applyInitialGuideVoice\(\)\{[\s\S]*?\n\}", comp_html)
    assert init_match is not None
    assert "localStorage.setItem" not in init_match.group(0)
    assert "writeStoredGuideVoice" not in init_match.group(0)

    # 12/12 dual-served HTML byte-for-byte parity & zero external CDNs
    for name in TWELVE_PORTAL_TEMPLATES:
        v1_bytes = (API_V1_DIR / name).read_bytes()
        static_bytes = (STATIC_DIR / name).read_bytes()
        assert v1_bytes == static_bytes, f"Dual-served parity mismatch: {name}"
        assert not EXTERNAL_CDN_RE.search(v1_bytes.decode("utf-8")), f"External CDN detected in {name}"

    # PR #102 copy hygiene lock across all modified files
    for path in (
        API_V1_DIR / "companion.html",
        STATIC_DIR / "companion.html",
        API_V1_DIR / "home.html",
        STATIC_DIR / "home.html",
        API_V1_DIR / "community.html",
        STATIC_DIR / "community.html",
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

    # Portal discovery audit & inventory exact match
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []
    assert generate_inventory(REPO_ROOT) == (REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md").read_text(
        encoding="utf-8"
    )
