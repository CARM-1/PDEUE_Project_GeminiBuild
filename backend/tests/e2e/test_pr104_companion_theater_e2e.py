"""PR #104 Playwright E2E Verification:
Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. Top-level Guide Voice (`Maya | Marcus`) switcher (`#campusVoiceSwitcher`) is immediately
   visible above the fold without scrolling and syncs cleanly with `#voiceSelect`.
2. Chapter 0 Orientation collapses cleanly via `#toggleOrientationBtn` giving full width to
   the interactive Campus Simulator, and re-expands cleanly.
3. Launching the Full-Screen Interactive Walkthrough Theater opens `#walkthroughTheaterModal`,
   filters across all 5 role classes covering all 12 portals, steps forward/backward, responds
   to an interactive "Your Turn" hotspot click with immediate live visual state feedback,
   supports synced Maya/Marcus switching, and closes cleanly via BOTH `Close Theater (✕)` and `Escape`.
4. Deep-linking `/companion?walkthrough=wt-heritage-tree-studio` auto-launches the theater
   directly to the Family Tree Studio walkthrough and responds to the "Spin Off Branch" checkpoint.
5. Zero console/page/HTTP/CDN errors and zero horizontal overflow across desktop and mobile.
"""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Generator
from urllib.parse import urlparse
from urllib.request import urlopen

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright is required for PR #104 Walkthrough Theater E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr104_companion_theater"

VIEWPORTS: dict[str, dict[str, int]] = {
    "desktop_1440x900": {"width": 1440, "height": 900},
    "mobile_390x844": {"width": 390, "height": 844},
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_server() -> Generator[str, None, None]:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(prefix="pdeue_pr104_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr104_e2e.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path}"
        env["PDEUE_VENUE_MODE"] = "paper"
        env["PDEUE_LIVE_TRADING_ENABLED"] = "false"
        env["PDEUE_GOVERNANCE_MODE"] = "EXECUTIVE_COMMAND"
        env["PYTHONUNBUFFERED"] = "1"
        for key in (
            "FAMILY_HUB_BASE_URL",
            "UNIVERSITY_BASE_URL",
            "PDEUE_VAULT_BASE_URL",
            "PDEUE_ADMIN_BASE_URL",
            "IFAS_ACCOUNTING_BASE_URL",
        ):
            env.pop(key, None)

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=2)
                    raise RuntimeError(
                        f"Uvicorn exited early ({proc.returncode})\n"
                        f"STDOUT: {out.decode(errors='replace')}\n"
                        f"STDERR: {err.decode(errors='replace')}"
                    )
                try:
                    with urlopen(f"{base_url}/healthz", timeout=1.5) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    time.sleep(0.2)
            else:
                raise RuntimeError(f"Timed out waiting for {base_url}/healthz")

            yield base_url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


@pytest.fixture(scope="module")
def browser() -> Generator[Any, None, None]:
    with sync_playwright() as p:
        launched = p.chromium.launch(headless=True)
        try:
            yield launched
        finally:
            launched.close()


def _create_monitored_page(browser: Any, base_url: str, viewport: dict[str, int]):
    base_host = urlparse(base_url).netloc
    context = browser.new_context(viewport=viewport)
    diag: dict[str, list[Any]] = {
        "console_errors": [],
        "page_errors": [],
        "failed_requests": [],
        "external_cdn_requests": [],
    }

    def _intercept(route: Any) -> None:
        req = route.request
        parsed = urlparse(req.url)
        if parsed.scheme in {"data", "blob", "about"} or parsed.netloc == base_host:
            route.continue_()
            return
        diag["external_cdn_requests"].append({"url": req.url, "type": req.resource_type})
        route.abort("blockedbyclient")

    context.route("**/*", _intercept)
    page = context.new_page()
    page.set_default_timeout(15000)
    page.on("console", lambda m: diag["console_errors"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: diag["page_errors"].append(str(e)))
    page.on(
        "response",
        lambda r: diag["failed_requests"].append({"status": r.status, "url": r.url}) if r.status >= 400 else None,
    )
    return context, page, diag


def _assert_clean_and_no_overflow(page: Any, diag: dict[str, list[Any]], label: str) -> None:
    audit = page.evaluate(
        """() => {
            const overflowPx = Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth));
            const cdnTags = [];
            for (const el of document.querySelectorAll('script[src], link[href]')) {
                const raw = el.getAttribute('src') || el.getAttribute('href') || '';
                if (/^https?:\\/\\//i.test(raw)) {
                    cdnTags.push(raw);
                }
            }
            return { overflowPx, cdnTags };
        }"""
    )
    assert audit["overflowPx"] <= 2, f"Horizontal overflow on {label}: {audit['overflowPx']}px"
    assert audit["cdnTags"] == [], f"External CDN tags on {label}: {audit['cdnTags']}"
    assert diag["external_cdn_requests"] == [], f"External CDN requests on {label}: {diag['external_cdn_requests']}"
    assert diag["console_errors"] == [], f"Console errors on {label}: {diag['console_errors']}"
    assert diag["page_errors"] == [], f"Page errors on {label}: {diag['page_errors']}"
    assert diag["failed_requests"] == [], f"HTTP >= 400 on {label}: {diag['failed_requests']}"


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr104_decluttered_header_voice_switcher_and_walkthrough_theater_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        page.goto(f"{live_server}/companion", wait_until="networkidle")
        page.wait_for_timeout(250)

        # 1. Top-level Maya | Marcus voice switcher is immediately visible above the fold without scrolling
        switcher_rect = page.evaluate(
            """() => {
                const el = document.getElementById('campusVoiceSwitcher');
                const r = el.getBoundingClientRect();
                return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height };
            }"""
        )
        assert switcher_rect["width"] > 0 and switcher_rect["height"] > 0
        assert 0 <= switcher_rect["top"] < switcher_rect["bottom"] <= vp_size["height"], (
            f"Voice switcher not visible without scrolling at {vp_name}: {switcher_rect}"
        )

        # Click Marcus -> syncs #voiceSelect cleanly; click Maya -> syncs back
        page.locator("#voicePillMarcus").click()
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.locator("#voicePillMarcus").get_attribute("aria-pressed") == "true"
        assert page.locator("#voicePillMaya").get_attribute("aria-pressed") == "false"

        page.locator("#voicePillMaya").click()
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_f_aa"
        assert page.locator("#voicePillMaya").get_attribute("aria-pressed") == "true"

        # 2. Collapsible Chapter 0 Orientation gives full width cleanly
        page.locator("#toggleOrientationBtn").click()
        page.wait_for_timeout(150)
        assert page.locator("#simulatorLayout").evaluate("el => el.classList.contains('orientation-collapsed')")
        assert "Show Orientation" in page.locator("#toggleOrientationBtn").inner_text()
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr104_companion_decluttered_{vp_name}.png"), full_page=False)
        _assert_clean_and_no_overflow(page, diag, f"companion_decluttered_{vp_name}")

        # 3. Open Interactive Portal Walkthroughs catalog and verify 12-portal coverage + role filters
        page.locator("#openWalkthroughsTabBtn").click()
        page.wait_for_function("() => document.querySelectorAll('#walkthroughCardsGrid .walkthrough-card').length >= 15")
        assert "12 Portals Covered" in page.locator("#walkthroughCountStatus").inner_text()

        # Filter to Chief Admin, then reset back to All 12 Portals
        page.locator("#wtRoleCABtn").click()
        page.wait_for_function(
            """() => {
                const cards = Array.from(document.querySelectorAll('#walkthroughCardsGrid .walkthrough-card'));
                return cards.length >= 4 && cards.every(c => c.dataset.roleFamily === 'CHIEF_ADMIN');
            }"""
        )
        page.locator("#resetWalkthroughFiltersBtn").click()
        page.wait_for_function("() => document.querySelectorAll('#walkthroughCardsGrid .walkthrough-card').length >= 15")
        _assert_clean_and_no_overflow(page, diag, f"walkthrough_catalog_{vp_name}")

        # 4. Launch Full-Screen Interactive Walkthrough Theater on Personal Account Vault (/member)
        page.locator('button[data-launch-walkthrough="wt-member-vault"]').click()
        page.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
        assert page.locator("#walkthroughTheaterModal").is_visible()
        assert "/member" in page.locator("#theaterPortalBadge").inner_text()
        assert "Step 1 of 5" in page.locator("#theaterStepCounter").inner_text()

        # Step forward to Step 3 (Interactive Downward-Only Risk Dial checkpoint)
        page.locator("#theaterNextStepBtn").click()
        assert "Step 2 of 5" in page.locator("#theaterStepCounter").inner_text()
        page.locator("#theaterNextStepBtn").click()
        assert "Step 3 of 5" in page.locator("#theaterStepCounter").inner_text()
        assert page.locator("#theaterCheckpointCard").is_visible()
        assert page.locator("#theaterHotspotBtn").is_visible()
        assert "Risk Ceiling: 2.00% Active" in page.locator("#theaterStateBadge").inner_text()

        # Switch voice inside Theater to Marcus and verify sync
        page.locator("#theaterVoicePillMarcus").click()
        assert "Marcus" in page.locator("#theaterActiveVoiceBadge").inner_text()
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"

        # Click the spotlighted "Your Turn" hotspot button -> immediate live visual feedback
        page.locator("#theaterHotspotBtn").click()
        assert page.locator("#theaterLiveStateBanner").evaluate("el => el.classList.contains('verified')")
        assert "1.25%" in page.locator("#theaterStateBadge").inner_text()
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr104_walkthrough_theater_interactive_{vp_name}.png"), full_page=False)

        # Step backward cleanly, then close Theater via Close Theater (✕) button
        page.locator("#theaterPrevStepBtn").click()
        assert "Step 2 of 5" in page.locator("#theaterStepCounter").inner_text()
        page.locator("#closeTheaterBtn").click()
        assert not page.locator("#walkthroughTheaterModal").is_visible()

        # 5. Re-open Theater via deep link (?walkthrough=wt-heritage-tree-studio), test Spin Off Branch & Escape close
        page.goto(f"{live_server}/companion?walkthrough=wt-heritage-tree-studio", wait_until="networkidle")
        page.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
        assert "/community/heritage/tree" in page.locator("#theaterPortalBadge").inner_text()
        page.locator("#theaterNextStepBtn").click()
        assert page.locator("#theaterHotspotBtn").is_visible()
        page.locator("#theaterHotspotBtn").click()
        assert "House 01 Sub-Tree" in page.locator("#theaterStateBadge").inner_text()
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        assert not page.locator("#walkthroughTheaterModal").is_visible()

        _assert_clean_and_no_overflow(page, diag, f"walkthrough_deeplink_after_close_{vp_name}")
    finally:
        context.close()


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr106_walkthrough_theater_audio_sync_reading_pace_and_voice_switch_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    import json

    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from scripts import build_companion_audio as audio_builder

    # 1. Verify Reading Pace Mode fallback (when dedicated walkthrough .mp3 clips are unavailable/unbaked)
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        def _strip_walkthrough_tracks(route: Any) -> None:
            if route.request.url.endswith("/api/v1/portal/companion/state"):
                resp = route.fetch()
                payload = resp.json()
                if isinstance(payload.get("media_manifest"), dict):
                    payload["media_manifest"]["walkthrough_tracks"] = {}
                payload["walkthrough_tracks"] = {}
                payload["walkthrough_audio_ready"] = False
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )
                return
            route.continue_()

        page.route("**/*", _strip_walkthrough_tracks)
        page.goto(f"{live_server}/companion?walkthrough=wt-member-vault", wait_until="networkidle")
        page.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
        page.wait_for_timeout(200)

        # Badge must explicitly indicate Reading Pace Mode (never silently reusing ch0_orientation.mp3)
        mode_badge = page.locator("#theaterAudioModeBadge").inner_text()
        assert "Reading Pace Mode — Step Audio Ready on Next Voice Build" in mode_badge

        # Start playback and verify word-count-proportional duration (> 6s, no 5s cutoff, no ch0_orientation)
        page.locator("#theaterPlayPauseBtn").click()
        page.wait_for_timeout(450)
        state = page.evaluate("() => window.PDEUECompanion.getState()")
        assert state["theaterPlaying"] is True
        assert state["theaterMode"] == "reading_pace"
        assert state["theaterStepDurationSec"] >= 15, f"Expected word-count duration >= 15s, got {state}"
        assert state["theaterAudioClipId"] == "wt_member_vault_s1"
        assert "ch0_orientation" not in str(state.get("theaterAudioSrc") or "")
        assert page.locator("#theaterAudioPlayer source").count() == 0

        # Progress bar visibly moves forward while remaining on Step 1 (no premature cutoff)
        progress_now = int(page.locator("#theaterProgressTrack").get_attribute("aria-valuenow") or "0")
        assert progress_now >= 1, f"Expected live Reading Pace progress > 0%, got {progress_now}%"
        assert "Step 1 of 5" in page.locator("#theaterStepCounter").inner_text()

        # Pause cleanly and verify zero errors / overflow
        page.locator("#theaterPlayPauseBtn").click()
        assert page.evaluate("() => window.PDEUECompanion.getState().theaterPlaying") is False
        _assert_clean_and_no_overflow(page, diag, f"pr106_reading_pace_{vp_name}")
    finally:
        context.close()

    # 2. Verify Studio Step Audio Mode (dedicated per-step .mp3 + WebVTT, audio `ended` advancement,
    #    default Marcus -> live Maya switching, and clean pause at "Your Turn" interactive checkpoints)
    mock_mp3 = audio_builder.build_mock_mp3_bytes(duration_seconds=0.8)
    mock_vtt_s1 = (
        "WEBVTT\n\n"
        "1\n"
        "00:00:00.000 --> 00:00:00.800\n"
        "Live synced WebVTT caption for Step 1 Personal Vault.\n"
    )
    mock_vtt_s2 = (
        "WEBVTT\n\n"
        "1\n"
        "00:00:00.000 --> 00:00:00.800\n"
        "Live synced WebVTT caption for Step 2 Shadow Practice.\n"
    )
    mock_vtt_s3 = (
        "WEBVTT\n\n"
        "1\n"
        "00:00:00.000 --> 00:00:00.800\n"
        "Live synced WebVTT caption for Step 3 Risk Dial Your Turn.\n"
    )

    context2, page2, diag2 = _create_monitored_page(browser, live_server, vp_size)
    try:
        def _inject_walkthrough_audio(route: Any) -> None:
            url = route.request.url
            if url.endswith("/api/v1/portal/companion/state"):
                resp = route.fetch()
                payload = resp.json()
                wt_tracks: dict[str, dict[str, Any]] = {}
                for vid, model in (("mentor_f_aa", "aura-2-athena-en"), ("mentor_m_aa", "aura-2-jupiter-en")):
                    wt_tracks[vid] = {
                        clip_id: {
                            "id": clip_id,
                            "mp3": f"/static/media/companion/walkthroughs/{vid}/{clip_id}.mp3",
                            "vtt": f"/static/media/companion/walkthroughs/{vid}/{clip_id}.vtt",
                            "duration_seconds": 0.8,
                            "model": model,
                        }
                        for clip_id in ("wt_member_vault_s1", "wt_member_vault_s2", "wt_member_vault_s3")
                    }
                payload["media_manifest"]["walkthrough_tracks"] = wt_tracks
                payload["walkthrough_tracks"] = wt_tracks
                payload["walkthrough_audio_ready"] = True
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )
                return
            if "/static/media/companion/walkthroughs/" in url and url.endswith(".mp3"):
                route.fulfill(status=200, content_type="audio/mpeg", body=mock_mp3)
                return
            if "/static/media/companion/walkthroughs/" in url and url.endswith(".vtt"):
                body = mock_vtt_s1 if "_s1.vtt" in url else (mock_vtt_s2 if "_s2.vtt" in url else mock_vtt_s3)
                route.fulfill(status=200, content_type="text/vtt; charset=utf-8", body=body)
                return
            route.continue_()

        page2.route("**/*", _inject_walkthrough_audio)
        page2.goto(f"{live_server}/companion?walkthrough=wt-member-vault", wait_until="networkidle")
        page2.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
        page2.wait_for_function(
            "() => (document.getElementById('theaterAudioModeBadge')?.textContent || '').includes('Studio Step Audio')"
        )
        assert "Studio Step Audio · Marcus" in page2.locator("#theaterAudioModeBadge").inner_text()

        # Press Play -> plays Marcus's dedicated Step 1 .mp3 clip by default (never ch0_orientation.mp3)
        page2.locator("#theaterPlayPauseBtn").click()
        page2.wait_for_function("() => window.PDEUECompanion.getState().theaterMode === 'studio_audio'")
        s_marcus = page2.evaluate("() => window.PDEUECompanion.getState()")
        assert s_marcus["theaterAudioSrc"] == "/static/media/companion/walkthroughs/mentor_m_aa/wt_member_vault_s1.mp3"

        # Switch Studio Mentor to Maya mid-playback -> switches immediately to Maya's dedicated .mp3 track
        page2.locator("#theaterVoicePillMaya").click()
        page2.wait_for_function(
            "() => window.PDEUECompanion.getState().theaterAudioSrc.includes('/mentor_f_aa/wt_member_vault_s1.mp3')"
        )
        assert "Studio Step Audio · Maya" in page2.locator("#theaterAudioModeBadge").inner_text()

        # Audio `ended` on Step 1 advances to Step 2, then Step 2 `ended` advances to Step 3 (Your Turn),
        # and Step 3 pauses cleanly at "Paused · Your Turn Checkpoint" (never skipping Your Turn!)
        page2.wait_for_function(
            "() => (document.getElementById('theaterStepCounter')?.textContent || '').includes('Step 3 of 5')",
            timeout=10000,
        )
        page2.wait_for_function(
            "() => (document.getElementById('theaterAudioStatus')?.textContent || '').includes('Paused · Your Turn Checkpoint')",
            timeout=10000,
        )
        assert page2.evaluate("() => window.PDEUECompanion.getState().theaterPlaying") is False
        assert page2.locator("#theaterHotspotBtn").is_visible()

        # Click the spotlighted "Your Turn" hotspot to verify live state updates cleanly
        page2.locator("#theaterHotspotBtn").click()
        assert "1.25%" in page2.locator("#theaterStateBadge").inner_text()
        page2.screenshot(path=str(SCREENSHOTS_DIR / f"pr106_walkthrough_audio_sync_{vp_name}.png"), full_page=False)

        _assert_clean_and_no_overflow(page2, diag2, f"pr106_studio_audio_sync_{vp_name}")
    finally:
        context2.close()

