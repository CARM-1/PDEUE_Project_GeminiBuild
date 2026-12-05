"""PR #106 Backend Verification Suite (Stage 2: Walkthrough Refresh, Full Scripts & Audio-Driven Step Sync):
1. All 16 walkthroughs (64 steps across all 12 portals) in `walkthroughs.json` have complete, natural-spoken
   `narration_script` and `caption_text`, globally unique deterministic `audio_clip_id`, post-PR #105 local PNG
   `stage_image` assets on disk, valid viewport-bounded spotlight coordinates, zero `ch0_orientation` reuse,
   zero raw engineering jargon on member-facing (`CLASS_M`) steps, and zero `\\bcalm(?:ly)?\\b` matches.
2. `build_companion_audio.py --walkthroughs --provider mock`, `--voice mentor_m_aa --force --provider mock`,
   and `--all --dry-run` run cleanly in `tmp_path` (never mutating real repo `.mp3`/manifest files), map
   `mentor_f_aa` -> `aura-2-athena-en` and `mentor_m_aa` -> `aura-2-jupiter-en`, preserve untouched Maya
   Campus tracks during selective Marcus rebuilds, emit valid `walkthrough_tracks` metadata (`text_sha256`,
   `vtt_sha256`, `duration_seconds`, `model`), and print accurate pre-flight character count & Deepgram cost.
3. `GET /api/v1/portal/companion/state` exposes `walkthrough_tracks` cleanly with `zero_runtime_tts_api: true`
   and fail-closed zero-CDN / zero-404 / zero-path-traversal filtering.
4. PR #102 copy hygiene lock, zero external CDNs, 12/12 dual-served HTML byte-for-byte parity, and
   Walkthrough Theater true audio-driven step sync markers in `companion.html`.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import List

from fastapi.testclient import TestClient
import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"
WALKTHROUGHS_JSON = STATIC_DIR / "media" / "playbooks" / "walkthroughs.json"
SCREENSHOTS_DIR = STATIC_DIR / "media" / "playbooks" / "screenshots"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.training_media_registry import (  # noqa: E402
    REQUIRED_WALKTHROUGH_PORTALS,
    load_walkthrough_catalog,
    validate_walkthrough_catalog,
)
from app.main import app  # noqa: E402
from scripts import build_companion_audio as audio_builder  # noqa: E402

client = TestClient(app)

CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(r"""<(?:script[^>]+src|link[^>]+href)=["']https?://""", re.IGNORECASE)
MEMBER_JARGON_RE = re.compile(
    r"\b(?:HttpOnly|PBKDF2|HTTP\s*403|HTTP\s*410|unilateral_execution|\?scma_id=|ADR-008|ADR-011|ADR-012)\b"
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


def test_pr106_all_16_walkthroughs_have_full_scripts_unique_clip_ids_post_pr105_pngs_and_spotlights() -> None:
    catalog = load_walkthrough_catalog(WALKTHROUGHS_JSON)
    errors = validate_walkthrough_catalog(catalog)
    assert errors == [], f"Walkthrough catalog validation errors: {errors}"

    walkthroughs = catalog["walkthroughs"]
    assert len(walkthroughs) >= 16

    covered_portals = {wt["portal_route"] for wt in walkthroughs}
    assert set(REQUIRED_WALKTHROUGH_PORTALS).issubset(covered_portals)

    seen_clip_ids: set[str] = set()
    total_steps = 0

    for wt in walkthroughs:
        wt_id = wt["walkthrough_id"]
        # Every walkthrough must point to a fresh local PNG screenshot (zero stale Campus audio_track_id)
        assert wt["stage_image"].startswith("/static/media/playbooks/screenshots/")
        assert wt["stage_image"].endswith(".png")
        assert "audio_track_id" not in wt, f"{wt_id} must not reuse Campus audio_track_id"

        png_name = wt["stage_image"].split("/")[-1]
        png_file = SCREENSHOTS_DIR / png_name
        assert png_file.is_file() and png_file.stat().st_size > 10_000, f"Missing/tiny PNG: {png_file}"

        is_member_facing = wt.get("role_family") == "CLASS_M"
        for step in wt["steps"]:
            total_steps += 1
            clip_id = step.get("audio_clip_id", "")
            assert re.fullmatch(r"wt_[a-z0-9_]+_s\d+", clip_id), f"Invalid audio_clip_id: {clip_id!r}"
            assert clip_id not in seen_clip_ids, f"Duplicate audio_clip_id: {clip_id}"
            seen_clip_ids.add(clip_id)

            assert "audio_track_id" not in step, f"{clip_id} must not reuse ch0_orientation or Campus audio_track_id"

            script = str(step.get("narration_script") or "").strip()
            caption = str(step.get("caption_text") or "").strip()
            narration = str(step.get("narration") or "").strip()
            assert len(script) >= 120, f"{clip_id} narration_script too short ({len(script)} chars)"
            assert len(caption) >= 120, f"{clip_id} caption_text too short ({len(caption)} chars)"
            assert len(narration) >= 120, f"{clip_id} narration too short ({len(narration)} chars)"

            for field_val in (script, caption, narration, step.get("title", ""), step.get("prompt", "")):
                assert not CALM_WORD_RE.search(str(field_val)), f"Copy hygiene violation in {clip_id}"

            if is_member_facing:
                assert not MEMBER_JARGON_RE.search(script), (
                    f"Member-facing step {clip_id} contains raw engineering jargon in narration_script: {script}"
                )

            spot = step["spotlight"]
            assert 0 <= spot["x_pct"] <= 100 and 0 <= spot["y_pct"] <= 100
            assert 0 < spot["w_pct"] <= 100 and 0 < spot["h_pct"] <= 100
            assert spot["x_pct"] + spot["w_pct"] <= 100.5
            assert spot["y_pct"] + spot["h_pct"] <= 100.5

    assert total_steps >= 60
    assert len(seen_clip_ids) == total_steps

    # Verify new post-PR #105 portal PNGs exist on disk
    for fname in (
        "home_hub.png",
        "login_signin.png",
        "activate_invite.png",
        "admin_tech_t3_desk.png",
        "heritage_hall_overview.png",
        "heritage_tree_botanical.png",
    ):
        p = SCREENSHOTS_DIR / fname
        assert p.is_file() and p.stat().st_size > 20_000, f"Expected refreshed post-PR #105 PNG: {p}"


def test_pr106_audio_builder_walkthroughs_voice_filter_models_and_dry_run_in_tmp_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    expected_wt_steps = len(audio_builder.extract_walkthrough_beats(WALKTHROUGHS_JSON))
    assert expected_wt_steps >= 64

    # 1. Verify default Deepgram Aura-2 models map Maya -> aura-2-athena-en and Marcus -> aura-2-jupiter-en
    maya = audio_builder.VOICE_BY_ID["mentor_f_aa"]
    marcus = audio_builder.VOICE_BY_ID["mentor_m_aa"]
    assert maya.deepgram_default_model == "aura-2-athena-en"
    assert marcus.deepgram_default_model == "aura-2-jupiter-en"

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg_pr106_test_only")
    monkeypatch.delenv("DEEPGRAM_VOICE_FEMALE", raising=False)
    monkeypatch.delenv("DEEPGRAM_VOICE_MALE", raising=False)
    dg_calls: List[httpx.Request] = []

    def dg_handler(request: httpx.Request) -> httpx.Response:
        dg_calls.append(request)
        return httpx.Response(
            200,
            content=audio_builder.build_mock_mp3_bytes(duration_seconds=1.1),
            headers={"content-type": "audio/mpeg"},
        )

    dg_provider = audio_builder.DeepgramTTSProvider(
        http_client=httpx.Client(transport=httpx.MockTransport(dg_handler)),
        sleep_fn=lambda _s: None,
    )
    assert dg_provider.model_for_voice(maya) == "aura-2-athena-en"
    assert dg_provider.model_for_voice(marcus) == "aura-2-jupiter-en"

    # 2. Seed initial Campus build in tmp_path (both voices)
    seed_rc = audio_builder.main(["--provider", "mock", "--output-dir", str(tmp_path)])
    assert seed_rc == 0
    manifest_after_seed = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest_after_seed["tracks"]["mentor_f_aa"]) == 25
    assert len(manifest_after_seed["tracks"]["mentor_m_aa"]) == 25
    maya_ch0_sha_before = manifest_after_seed["tracks"]["mentor_f_aa"]["ch0_orientation"]["sha256"]

    # 3. Run `--walkthroughs --voice mentor_m_aa --force --provider mock` via CLI into tmp_path
    wt_rc = audio_builder.main(
        [
            "--walkthroughs",
            "--voice",
            "mentor_m_aa",
            "--force",
            "--provider",
            "mock",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert wt_rc == 0
    wt_out = capsys.readouterr().out
    assert "[PDEUE Audio Pre-Flight Summary]" in wt_out
    assert "aura-2-jupiter-en" in wt_out
    assert "est_deepgram_aura2_cost=$" in wt_out

    manifest_after_wt = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    # Maya's existing Campus tracks must remain 100% untouched!
    assert len(manifest_after_wt["tracks"]["mentor_f_aa"]) == 25
    assert manifest_after_wt["tracks"]["mentor_f_aa"]["ch0_orientation"]["sha256"] == maya_ch0_sha_before
    # Marcus's walkthrough tracks must be populated for all steps!
    marcus_wt = manifest_after_wt["walkthrough_tracks"]["mentor_m_aa"]
    assert len(marcus_wt) == expected_wt_steps
    assert "mentor_f_aa" not in manifest_after_wt["walkthrough_tracks"]

    sample_clip = marcus_wt["wt_home_hub_s1"]
    assert sample_clip["mp3"] == "/static/media/companion/walkthroughs/mentor_m_aa/wt_home_hub_s1.mp3"
    assert sample_clip["vtt"] == "/static/media/companion/walkthroughs/mentor_m_aa/wt_home_hub_s1.vtt"
    assert sample_clip["duration_seconds"] > 0.5
    assert len(sample_clip["text_sha256"]) == 64
    assert len(sample_clip["vtt_sha256"]) == 64
    assert sample_clip["model"] == "mock-mpeg1-l3-silent"
    assert (tmp_path / "walkthroughs" / "mentor_m_aa" / "wt_home_hub_s1.mp3").is_file()
    assert (tmp_path / "walkthroughs" / "mentor_m_aa" / "wt_home_hub_s1.vtt").read_text(encoding="utf-8").startswith("WEBVTT\n\n")

    # 4. Run `--walkthroughs --provider mock` for BOTH voices -> Marcus hits cache, Maya synthesizes all steps
    both_rc = audio_builder.main(
        [
            "--walkthroughs",
            "--provider",
            "mock",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert both_rc == 0
    both_out = capsys.readouterr().out
    assert f"synthesized={expected_wt_steps} cached={expected_wt_steps}" in both_out
    manifest_both = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest_both["walkthrough_tracks"]["mentor_f_aa"]) == expected_wt_steps
    assert len(manifest_both["walkthrough_tracks"]["mentor_m_aa"]) == expected_wt_steps

    # 5. Dry-run with `--provider deepgram --all --voice mentor_m_aa --force --dry-run` makes ZERO API calls
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    dry_rc = audio_builder.main(
        [
            "--all",
            "--voice",
            "mentor_m_aa",
            "--force",
            "--provider",
            "deepgram",
            "--dry-run",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert dry_rc == 0
    dry_out = capsys.readouterr().out
    assert "deepgram_model=aura-2-jupiter-en" in dry_out
    assert "dry_run=True" in dry_out
    assert len(dg_calls) == 0


def test_pr106_companion_state_exposes_walkthrough_tracks_zero_runtime_tts_and_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio_builder.build_companion_audio(
        provider=audio_builder.MockTTSProvider(),
        output_dir=tmp_path,
        only_beat_ids=["wt_home_hub_s1", "wt_member_vault_s1"],
        include_campus=False,
        include_walkthroughs=True,
    )

    # Inject hostile CDN, missing 404, and path traversal entries into walkthrough_tracks
    manifest_path = tmp_path / "manifest.json"
    mutated = json.loads(manifest_path.read_text(encoding="utf-8"))
    mutated["walkthrough_tracks"]["mentor_f_aa"]["evil_cdn"] = {
        "mp3": "https://cdn.example.com/wt.mp3",
        "vtt": "https://cdn.example.com/wt.vtt",
    }
    mutated["walkthrough_tracks"]["mentor_f_aa"]["missing_404"] = {
        "mp3": "/static/media/companion/walkthroughs/mentor_f_aa/not_there.mp3",
    }
    mutated["walkthrough_tracks"]["mentor_f_aa"]["traversal_hack"] = {
        "mp3": "/static/media/companion/walkthroughs/../../secret.mp3",
    }
    manifest_path.write_text(json.dumps(mutated), encoding="utf-8")

    monkeypatch.setenv("PDEUE_COMPANION_MEDIA_DIR", str(tmp_path))
    resp = client.get("/api/v1/portal/companion/state")
    assert resp.status_code == 200
    state = resp.json()

    assert state["zero_runtime_tts_api"] is True
    assert state["walkthrough_audio_ready"] is True
    mm = state["media_manifest"]
    assert mm["zero_runtime_tts_api"] is True
    assert "walkthrough_tracks" in mm
    assert state["walkthrough_tracks"] == mm["walkthrough_tracks"]

    maya_wt = mm["walkthrough_tracks"]["mentor_f_aa"]
    assert set(maya_wt.keys()) == {"wt_home_hub_s1", "wt_member_vault_s1"}
    assert "evil_cdn" not in maya_wt
    assert "missing_404" not in maya_wt
    assert "traversal_hack" not in maya_wt
    assert maya_wt["wt_home_hub_s1"]["mp3"] == "/static/media/companion/walkthroughs/mentor_f_aa/wt_home_hub_s1.mp3"
    assert maya_wt["wt_home_hub_s1"]["vtt"] == "/static/media/companion/walkthroughs/mentor_f_aa/wt_home_hub_s1.vtt"


def test_pr106_copy_hygiene_zero_cdn_12_portal_parity_and_audio_sync_markers() -> None:
    targets = [
        WALKTHROUGHS_JSON,
        API_V1_DIR / "companion.html",
        STATIC_DIR / "companion.html",
        BACKEND_DIR / "app" / "api" / "v1" / "portal_router.py",
        BACKEND_DIR / "app" / "domain" / "training_media_registry.py",
        BACKEND_DIR / "scripts" / "build_companion_audio.py",
        BACKEND_DIR / "scripts" / "generate_playbook_screenshots.py",
    ]
    violations: list[str] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if CALM_WORD_RE.search(line):
                violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert violations == [], "Disallowed phrasing found:\n" + "\n".join(violations)

    for name in TWELVE_PORTAL_TEMPLATES:
        v1_bytes = (API_V1_DIR / name).read_bytes()
        static_bytes = (STATIC_DIR / name).read_bytes()
        assert v1_bytes == static_bytes, f"Dual-served parity mismatch: {name}"
        assert not EXTERNAL_CDN_RE.search(v1_bytes.decode("utf-8")), f"External CDN detected in {name}"

    comp_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    assert "4800/theaterSpeed" not in comp_html, "Legacy 5-second Walkthrough Theater cutoff must be permanently removed"
    for marker in (
        'id="theaterAudioModeBadge"',
        'id="theaterStepProgressFill"',
        "Reading Pace Mode — Step Audio Ready on Next Voice Build",
        "getWalkthroughStepTrack",
        "computeReadingPaceSeconds",
        "theaterAudio.onended",
    ):
        assert marker in comp_html, f"Missing PR #106 Walkthrough Theater audio-sync marker: {marker}"
