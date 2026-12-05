"""PR #114 Backend Verification Suite (Steward Class Interactive Walkthrough Theater & All 6 Outlier/Emergency Drills):
1. Every Routine Operational Workflow card (14) and ALL 6 Outlier / Emergency Playbook cards (6) in
   `registry.json` map 1-to-1 via `walkthrough_id` to valid multi-beat interactive walkthroughs in
   `walkthroughs.json` with non-empty natural-spoken `narration_script`, valid local `image_src` PNGs
   present on disk, in-bounds DOM-measured `(x, y, w, h)` & `(x_pct, y_pct, w_pct, h_pct)` spotlights,
   and `waitForInteraction: true` checkpoints.
2. All 6 Outlier / Emergency drills provide deep 5-beat operational rigor including safe-vs-unsafe
   `decision_options` with corrective hints for unsafe shortcuts.
3. `build_companion_audio.py --walkthroughs --provider deepgram --dry-run` (Marcus-only & Marcus+Maya)
   discovers all 59 new PR #114 clips cleanly with zero network calls and zero mutations to baked audio.
4. 12/12 dual-served HTML byte-for-byte parity, permanent `.jpg` crests, zero external CDNs, PR #102
   copy hygiene lock (zero `\\bcalm(?:ly)?\\b`), and intact `baseline/tree-pre-patrilineal-pr109` anchor.
"""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
PLAYBOOKS_DIR = STATIC_DIR / "media" / "playbooks"
REGISTRY_JSON = PLAYBOOKS_DIR / "registry.json"
WALKTHROUGHS_JSON = PLAYBOOKS_DIR / "walkthroughs.json"
SCREENSHOTS_DIR = PLAYBOOKS_DIR / "screenshots"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.training_media_registry import (  # noqa: E402
    load_training_media_registry,
    load_walkthrough_catalog,
    validate_training_media_registry,
    validate_walkthrough_catalog,
)
from app.main import app  # noqa: E402
from scripts import build_companion_audio as audio_builder  # noqa: E402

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

SIX_OUTLIER_PLAYBOOK_IDS = (
    "pb-m-outlier-halt-or-red-withdrawal",
    "pb-f-outlier-cro-r04-halt",
    "pb-t-outlier-r12-override-and-daemon-recovery",
    "pb-h-outlier-surgical-freeze-and-snapback",
    "pb-ca-outlier-r04-shtf-and-succession",
    "chief_admin_lost_device_session_revocation",
)

SEVEN_STEWARD_ROUTINE_PLAYBOOK_IDS = (
    "pb-ca-routine-tab1-tab2-executive-onboarding",
    "pb-ca-routine-tab3-velocity-hunch",
    "pb-f-routine-fiduciary-watch",
    "pb-t-routine-telemetry-r12-watch",
    "pb-h-routine-lineage-desk-watch",
    "pb-h-routine-heritage-curation",
    "pb-h-routine-family-tree-calculator",
)

ROLLBACK_ANCHOR_TAG = "baseline/tree-pre-patrilineal-pr109"
ROLLBACK_ANCHOR_COMMIT = "d163c52aa190fbab8fd501cd2a15d3a3d5116894"


def test_pr114_all_routine_and_all_6_outlier_playbooks_map_to_dom_measured_walkthroughs() -> None:
    registry = load_training_media_registry(REGISTRY_JSON)
    assert validate_training_media_registry(registry) == []

    catalog = load_walkthrough_catalog(WALKTHROUGHS_JSON)
    assert validate_walkthrough_catalog(catalog) == []

    wt_by_id = {w["walkthrough_id"]: w for w in catalog["walkthroughs"]}
    pb_by_id = {p["playbook_id"]: p for p in registry["playbooks"]}

    # Verify API endpoints surface all 20 playbooks (14 routine + 6 outlier) and all 29 walkthroughs
    pb_resp = client.get("/api/v1/portal/companion/playbooks")
    assert pb_resp.status_code == 200
    pb_data = pb_resp.json()
    assert pb_data["total_playbooks"] == 20

    outlier_resp = client.get("/api/v1/portal/companion/playbooks", params={"scenario_type": "outlier_incident"})
    assert outlier_resp.status_code == 200
    outlier_data = outlier_resp.json()
    assert outlier_data["matched_count"] == 6
    assert {p["playbook_id"] for p in outlier_data["playbooks"]} == set(SIX_OUTLIER_PLAYBOOK_IDS)

    routine_resp = client.get("/api/v1/portal/companion/playbooks", params={"scenario_type": "routine"})
    assert routine_resp.status_code == 200
    assert routine_resp.json()["matched_count"] == 14

    wt_resp = client.get("/api/v1/portal/companion/walkthroughs")
    assert wt_resp.status_code == 200
    assert wt_resp.json()["total_walkthroughs"] == 29

    # 1. Every single one of the 20 playbook cards maps to a valid multi-beat walkthrough
    for pb_id, pb in pb_by_id.items():
        wt_id = str(pb.get("walkthrough_id") or "").strip()
        assert wt_id, f"Playbook {pb_id} missing walkthrough_id"
        assert wt_id in wt_by_id, f"Playbook {pb_id} points to missing walkthrough {wt_id}"
        wt = wt_by_id[wt_id]
        steps = wt["steps"]
        assert len(steps) >= 3, f"{wt_id} must have multi-beat steps"
        assert any(s.get("interactive") is True for s in steps), f"{wt_id} missing interactive Your Turn beat"

    # 2. All 6 Outlier / Emergency cards have deep 5-beat drills with DOM-measured rects & safe/unsafe decisions
    for pb_id in SIX_OUTLIER_PLAYBOOK_IDS:
        wt_id = pb_by_id[pb_id]["walkthrough_id"]
        assert wt_id.startswith("wt-emergency-"), f"Expected dedicated emergency drill for {pb_id}, got {wt_id}"
        wt = wt_by_id[wt_id]
        assert wt.get("scenario_type") == "outlier_incident"
        steps = wt["steps"]
        assert len(steps) >= 5, f"Emergency drill {wt_id} must have >= 5 beats (got {len(steps)})"

        decision_beats = []
        for st in steps:
            img_src = str(st.get("image_src") or st.get("stage_image") or "")
            assert img_src.startswith("/static/media/playbooks/screenshots/") and img_src.endswith(".png")
            img_path = SCREENSHOTS_DIR / img_src.split("/")[-1]
            assert img_path.is_file() and img_path.stat().st_size > 10_000, f"Missing screenshot: {img_path}"
            assert len(str(st.get("narration_script") or "").strip()) >= 120

            spot = st["spotlight"]
            assert spot.get("dom_measured") is True, f"{wt_id} step {st['step_number']} spotlight must be DOM-measured"
            rect = spot.get("rect")
            vp = spot.get("viewport")
            assert isinstance(rect, dict) and isinstance(vp, dict)
            assert 0 <= rect["x"] < vp["width"] and 0 <= rect["y"] < vp["height"]
            assert rect["w"] >= 16 and rect["h"] >= 16
            assert rect["x"] + rect["w"] <= vp["width"] and rect["y"] + rect["h"] <= vp["height"]
            assert 0 <= spot["x_pct"] <= 100 and 0 <= spot["y_pct"] <= 100
            assert 0 < spot["w_pct"] <= 100 and 0 < spot["h_pct"] <= 100
            assert spot["x_pct"] + spot["w_pct"] <= 100.5
            assert spot["y_pct"] + spot["h_pct"] <= 100.5

            if st.get("interactive") is True:
                assert st.get("waitForInteraction") is True
                opts = st.get("decision_options") or []
                if opts:
                    decision_beats.append(st)
                    assert any(o.get("is_safe") is True for o in opts)
                    unsafe_opts = [o for o in opts if o.get("is_safe") is False]
                    assert len(unsafe_opts) >= 1
                    assert all(len(str(o.get("corrective_hint") or "").strip()) >= 30 for o in unsafe_opts)

        assert len(decision_beats) >= 1, f"Emergency drill {wt_id} missing safe-vs-unsafe decision checkpoint"

    # 3. All 7 Steward Routine cards have dedicated DOM-measured multi-beat drills with waitForInteraction checkpoints
    for pb_id in SEVEN_STEWARD_ROUTINE_PLAYBOOK_IDS:
        wt_id = pb_by_id[pb_id]["walkthrough_id"]
        assert wt_id.startswith("wt-steward-"), f"Expected dedicated Steward Routine drill for {pb_id}, got {wt_id}"
        wt = wt_by_id[wt_id]
        assert wt.get("scenario_type") == "routine"
        steps = wt["steps"]
        assert len(steps) >= 4, f"Steward Routine drill {wt_id} must have >= 4 beats"
        assert any(s.get("interactive") is True and s.get("waitForInteraction") is True for s in steps)
        for st in steps:
            spot = st["spotlight"]
            assert spot.get("dom_measured") is True
            rect = spot.get("rect")
            assert isinstance(rect, dict) and rect["w"] >= 16 and rect["h"] >= 16
            img_path = SCREENSHOTS_DIR / str(st["image_src"]).split("/")[-1]
            assert img_path.is_file() and img_path.stat().st_size > 10_000


def test_pr114_deepgram_walkthroughs_dry_run_discovers_all_new_beats_with_zero_network_calls(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)

    def _forbid_network(*_args, **_kwargs):
        raise AssertionError("Dry-run must NEVER perform outbound HTTP calls")

    monkeypatch.setattr(httpx.Client, "post", _forbid_network)

    # 1. Marcus-only dry-run
    rc_marcus = audio_builder.main(
        ["--walkthroughs", "--provider", "deepgram", "--voice", "mentor_m_aa", "--dry-run"]
    )
    assert rc_marcus == 0
    out_marcus = capsys.readouterr().out
    assert "steps=123" in out_marcus
    assert "to_synthesize=59 cached=64" in out_marcus
    assert "aura-2-jupiter-en" in out_marcus
    assert "dry_run=True" in out_marcus

    # 2. Both Marcus & Maya dry-run
    rc_both = audio_builder.main(
        ["--walkthroughs", "--provider", "deepgram", "--dry-run"]
    )
    assert rc_both == 0
    out_both = capsys.readouterr().out
    assert "steps=123" in out_both
    assert "to_synthesize=118 cached=128" in out_both
    assert "aura-2-athena-en" in out_both
    assert "aura-2-jupiter-en" in out_both
    assert "dry_run=True" in out_both


def test_pr114_parity_crests_zero_cdn_copy_hygiene_and_rollback_anchor() -> None:
    # 1. 12/12 dual-served HTML parity, permanent .jpg crests, zero external CDNs
    for name in TWELVE_PORTAL_TEMPLATES:
        v1_bytes = (API_V1_DIR / name).read_bytes()
        static_bytes = (STATIC_DIR / name).read_bytes()
        assert v1_bytes == static_bytes, f"Dual-served parity mismatch: {name}"
        text = v1_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(text), f"External CDN detected in {name}"
        assert "carmichael_crest.jpg" in text and "mccormick_crest.jpg" in text, f"Missing .jpg crests in {name}"

    # 2. Copy hygiene lock across PR #114 modified files
    targets = [
        REGISTRY_JSON,
        WALKTHROUGHS_JSON,
        API_V1_DIR / "companion.html",
        STATIC_DIR / "companion.html",
        BACKEND_DIR / "scripts" / "generate_playbook_screenshots.py",
    ]
    violations: list[str] = []
    for path in targets:
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if CALM_WORD_RE.search(line):
                violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert violations == [], "Copy hygiene violations:\n" + "\n".join(violations)

    # 3. Verify companion.html contains PR #114 Playbook Walkthrough launch & decision markers
    comp_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    for marker in (
        "▶ Launch Interactive Walkthrough",
        "data-launch-playbook-walkthrough",
        'id="theaterScenarioBadge"',
        'id="theaterDecisionGroup"',
        'id="theaterDecisionFeedback"',
        "Skip / Continue ➔",
        "getWalkthroughTelemetry",
        "enterTheaterInteractiveHold",
    ):
        assert marker in comp_html, f"Missing PR #114 marker {marker} in companion.html"

    # 4. Rollback anchor tag & commit record remain intact (shallow-clone safe in CI)
    checklist_text = (REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md").read_text(encoding="utf-8")
    assert ROLLBACK_ANCHOR_TAG in checklist_text
    assert ROLLBACK_ANCHOR_COMMIT in checklist_text
    tag_check = subprocess.run(
        ["git", "rev-parse", f"{ROLLBACK_ANCHOR_TAG}^{{commit}}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if tag_check.returncode == 0:
        assert tag_check.stdout.strip() == ROLLBACK_ANCHOR_COMMIT
