"""PR #109 Playwright Sync & Telemetry Auditor + Portal Verification E2E:
Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. Sync & Telemetry Auditor for Unified Onboarding Theater:
   - Launches `/home` -> clicks Start Guided Onboarding with Marcus -> opens `/companion?onboarding=1`.
   - Steps through Lesson 1 (Family Tree -> Family Hearth -> Personal Account), plays each step's
     audio track, and records a structured JSON timeline (`step_index`, `audio_src`,
     `initial_current_time`, `image_src`, `spotlight_visible`, `caption_text`).
   - Asserts `initial_current_time < 0.25`, non-broken `image_src` matching each step's topic
     (`heritage_tree`, `community`, `member`), visible spotlight ring, non-stale caption text,
     and zero console/page/HTTP/404/CDN errors.
2. Decluttered `/companion` top header (`#campusInfoDrawer` collapsed by default, University
   stage sits cleanly above the fold on 1440x900 and 390x844) + Interactive Hold-and-Resume
   pauses (`waitForInteraction: true`) holding indefinitely until the spotlighted control is
   manipulated, auto-resuming upon interaction, and supporting the discreet `[Skip / Continue ➔]`
   fallback button.
3. `/admin/tech` renders `carmichael_crest.jpg` + `mccormick_crest.jpg` cleanly (`naturalWidth > 0`)
   with zero legacy inline shield `<svg>` (`aria-label="Carmichael-McCormick Institutional Shield"`).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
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
    reason="Playwright is required for PR #109 Sync & Telemetry Auditor E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr109_sync_auditor"
CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)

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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr109_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr109_e2e.db"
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
        if parsed.hostname == "meet.jit.si" and req.resource_type == "document":
            route.abort("blockedbyclient")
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
            const visibleText = (document.body && document.body.innerText) || '';
            return { overflowPx, cdnTags, visibleText };
        }"""
    )
    assert audit["overflowPx"] <= 2, f"Horizontal overflow on {label}: {audit['overflowPx']}px"
    assert audit["cdnTags"] == [], f"External CDN tags on {label}: {audit['cdnTags']}"
    assert CALM_WORD_RE.search(audit["visibleText"]) is None, f"Disallowed wording rendered on {label}"
    assert diag["external_cdn_requests"] == [], f"External CDN requests on {label}: {diag['external_cdn_requests']}"
    assert diag["console_errors"] == [], f"Console errors on {label}: {diag['console_errors']}"
    assert diag["page_errors"] == [], f"Page errors on {label}: {diag['page_errors']}"
    assert diag["failed_requests"] == [], f"HTTP >= 400 on {label}: {diag['failed_requests']}"


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr109_sync_telemetry_auditor_interactive_pause_and_tech_crests_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        # ------------------------------------------------------------------
        # 1. SYNC & TELEMETRY AUDITOR: /home -> Start Guided Onboarding -> Lesson 1
        # ------------------------------------------------------------------
        page.goto(f"{live_server}/home", wait_until="networkidle")
        assert "Start Guided Onboarding with Marcus" in page.locator("#homeStartOnboardingBtn").inner_text()

        page.locator("#homeStartOnboardingBtn").click()
        page.wait_for_selector("#unifiedOnboardingModal:not(.hidden)")
        page.wait_for_function("() => Boolean(window.PDEUECompanionMedia && window.PDEUECompanionMedia.manifest)")

        # Marcus default preserved (PR #107)
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert "Active: Marcus" in page.locator("#onboardingHeaderActiveVoicePill").inner_text()

        expected_lesson1 = [
            (0, "ob_l1_tree", "heritage_tree", "wt_heritage_tree_studio_s1", "Open Full-Screen Tree Studio"),
            (1, "ob_l1_hearth", "community", "wt_community_hearth_s1", "Benefactor's Welcome"),
            (2, "ob_l1_account", "member", "wt_member_vault_s1", "Funding Instructions"),
        ]
        timeline: list[dict[str, Any]] = []

        # Start playback on Step 0 so each step exercises clean 0.0s audio start + VTT cue reset
        page.locator("#onboardingPlayPauseBtn").click()

        for idx, step_id, expected_img_token, expected_clip_id, expected_caption_hint in expected_lesson1:
            if idx > 0:
                page.locator("#onboardingNextStepBtn").click()

            # Wait for the step's bound image to finish loading and telemetry to record the new clip
            page.wait_for_function(
                """([wantIdx, wantClip]) => {
                    const img = document.getElementById('onboardingStageImg');
                    const st = window.PDEUECompanion && window.PDEUECompanion.getOnboardingState();
                    if (!st || st.stepIndex !== wantIdx) return false;
                    if (!img || !img.complete || img.naturalWidth <= 0) return false;
                    return st.telemetry && st.telemetry.audio_clip_id === wantClip && Boolean(st.audioSrc);
                }""",
                arg=[idx, expected_clip_id],
            )

            sample = page.evaluate(
                """() => {
                    const st = window.PDEUECompanion.getOnboardingState();
                    const tel = st.telemetry || {};
                    const img = document.getElementById('onboardingStageImg');
                    const ring = document.getElementById('onboardingSpotlightRing');
                    const cap = document.getElementById('onboardingTranscript');
                    const audio = document.getElementById('onboardingAudioPlayer');
                    const ringRect = ring ? ring.getBoundingClientRect() : null;
                    return {
                        step_index: st.stepIndex,
                        step_id: st.stepId,
                        audio_clip_id: st.audioClipId,
                        audio_src: st.audioSrc || (tel.audio_src || ''),
                        initial_current_time: typeof tel.initial_current_time === 'number' ? tel.initial_current_time : (audio ? audio.currentTime : 99),
                        live_current_time: audio ? Number(audio.currentTime || 0) : 0,
                        image_src: img ? (img.getAttribute('src') || '') : '',
                        image_natural_width: img ? img.naturalWidth : 0,
                        spotlight_visible: Boolean(ring && ringRect && ringRect.width > 0 && ringRect.height > 0),
                        spotlight_label: document.getElementById('onboardingSpotlightLabel') ? document.getElementById('onboardingSpotlightLabel').textContent.trim() : '',
                        caption_text: cap ? cap.textContent.trim() : '',
                    };
                }"""
            )
            timeline.append(sample)

            assert sample["step_index"] == idx
            assert sample["step_id"] == step_id
            assert sample["audio_clip_id"] == expected_clip_id
            assert "mentor_m_aa" in sample["audio_src"] and sample["audio_src"].endswith(f"{expected_clip_id}.mp3"), (
                f"Unexpected audio_src for step {idx}: {sample}"
            )
            assert sample["initial_current_time"] < 0.25, (
                f"Mid-sentence audio start detected on step {idx}: initial_current_time={sample['initial_current_time']}"
            )
            assert expected_img_token in sample["image_src"], (
                f"Mismatched image_src on step {idx}: expected '{expected_img_token}' in {sample['image_src']}"
            )
            assert sample["image_natural_width"] > 0, f"Broken image on step {idx}: {sample}"
            assert sample["spotlight_visible"] is True, f"Spotlight hidden on step {idx}: {sample}"
            assert sample["caption_text"] != "", f"Empty caption_text on step {idx}"
            assert expected_caption_hint.lower() in sample["caption_text"].lower(), (
                f"Stale or mismatched caption on step {idx}: expected '{expected_caption_hint}' in '{sample['caption_text']}'"
            )

            # Advance audio mid-clip before clicking Next to prove next step strictly resets to 0.0s
            page.evaluate(
                """() => {
                    const a = document.getElementById('onboardingAudioPlayer');
                    if (a && Number.isFinite(a.duration) && a.duration > 3) {
                        try { a.currentTime = 3.2; } catch (_e) {}
                    }
                }"""
            )

        # Persist structured Sync & Telemetry Auditor JSON timeline
        timeline_path = SCREENSHOTS_DIR / f"onboarding_sync_timeline_{vp_name}.json"
        timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
        page.wait_for_timeout(450)
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr109_onboarding_lesson1_sync_{vp_name}.png"), full_page=False)

        # Close Onboarding cleanly
        page.locator("#onboardingSaveExitBtn").click()
        assert not page.locator("#unifiedOnboardingModal").is_visible()

        # ------------------------------------------------------------------
        # 2. DECLUTTERED /companion TOP HEADER & ABOVE-THE-FOLD STAGE CHECK
        # ------------------------------------------------------------------
        header_geom = page.evaluate(
            """() => {
                const drawer = document.getElementById('campusInfoDrawer');
                const sim = document.getElementById('simulator');
                const header = document.querySelector('.portal-header-shell');
                const switcher = document.getElementById('campusVoiceSwitcher');
                return {
                    drawerPresent: Boolean(drawer),
                    drawerOpen: Boolean(drawer && drawer.open),
                    headerHeight: header ? Math.round(header.getBoundingClientRect().height) : 9999,
                    simTop: sim ? Math.round(sim.getBoundingClientRect().top) : 9999,
                    switcherVisible: Boolean(switcher && switcher.getBoundingClientRect().height > 0),
                };
            }"""
        )
        assert header_geom["drawerPresent"] is True
        assert header_geom["drawerOpen"] is False, "Secondary info drawer should be collapsed by default"
        assert header_geom["switcherVisible"] is True
        # University stage sits cleanly above the fold on both desktop and mobile
        assert header_geom["simTop"] < vp_size["height"] * 0.65, (
            f"University stage pushed too far down at {vp_name}: {header_geom}"
        )
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr109_companion_header_{vp_name}.png"), full_page=False)

        # ------------------------------------------------------------------
        # 3. INTERACTIVE HOLD-AND-RESUME PAUSES (Risk Dial + Fallback Skip)
        # ------------------------------------------------------------------
        # Jump to Chapter 2 Beat 1 (ch2_b1 -> #riskSlider, waitForInteraction: true)
        page.evaluate("() => { window.PDEUECompanion.seek(45, true); window.PDEUECompanion.play(); }")
        page.wait_for_function("() => window.PDEUECompanion.getState().activeBeatIndex === 3 && window.PDEUECompanion.getState().playing === true")

        # Simulate beat audio completion -> must enter sustained waiting_interaction hold
        page.evaluate("() => { const a = document.getElementById('companionAudioPlayer'); a.dispatchEvent(new Event('ended')); }")
        page.wait_for_selector("#interactiveHoldPromptWrap")

        hold_state = page.evaluate("() => window.PDEUECompanion.getState().interactiveHold")
        assert hold_state["state"] == "waiting_interaction"
        assert hold_state["waitForInteraction"] is True
        assert hold_state["interactionTarget"] == "#riskSlider"
        assert "Adjust the Risk Dial to continue" in page.locator("#interactiveHoldPromptText").inner_text()
        assert "Skip / Continue" in page.locator("#interactiveHoldSkipBtn").inner_text()

        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr109_interactive_hold_risk_dial_{vp_name}.png"), full_page=False)

        # Confirm sustained hold: after 450ms it MUST STILL be on Beat 3 (index 3), never auto-advancing
        page.wait_for_timeout(450)
        assert page.evaluate("() => window.PDEUECompanion.getState().activeBeatIndex") == 3
        assert page.evaluate("() => window.PDEUECompanion.getState().interactiveHold.state") == "waiting_interaction"

        # Manipulate the Risk Dial -> automatically resumes lesson to Beat 4 (index 4: ch2_b2)
        page.locator("#riskSlider").evaluate(
            """(el) => {
                el.value = '150';
                el.dispatchEvent(new Event('input', { bubbles: true }));
            }"""
        )
        page.wait_for_function("() => window.PDEUECompanion.getState().activeBeatIndex === 4")
        assert page.evaluate("() => window.PDEUECompanion.getState().playing") is True
        assert page.locator("#interactiveHoldPromptWrap").count() == 0

        # Now on Beat 4 (ch2_b2 -> #freezeRisk, waitForInteraction: true), verify fallback [Skip / Continue ➔]
        page.evaluate("() => { const a = document.getElementById('companionAudioPlayer'); a.dispatchEvent(new Event('ended')); }")
        page.wait_for_selector("#interactiveHoldPromptWrap")
        assert page.evaluate("() => window.PDEUECompanion.getState().interactiveHold.state") == "waiting_interaction"
        page.locator("#interactiveHoldSkipBtn").click()
        page.wait_for_function("() => window.PDEUECompanion.getState().activeBeatIndex === 5")
        assert page.locator("#interactiveHoldPromptWrap").count() == 0

        # Pause cleanly before navigating to /admin/tech
        page.evaluate("() => window.PDEUECompanion.pause()")
        _assert_clean_and_no_overflow(page, diag, f"companion_interactive_hold_{vp_name}")

        # ------------------------------------------------------------------
        # 4. /admin/tech PERMANENT .JPG CREST LOCKUP (ZERO LEGACY SHIELD SVG)
        # ------------------------------------------------------------------
        page.goto(f"{live_server}/admin/tech", wait_until="networkidle")
        tech_crests = page.evaluate(
            """() => {
                const imgs = Array.from(document.querySelectorAll('.brand-crests img.brand-crest')).map(img => ({
                    src: img.getAttribute('src') || '',
                    complete: img.complete,
                    naturalWidth: img.naturalWidth,
                }));
                const legacySvg = document.querySelector('svg[aria-label="Carmichael-McCormick Institutional Shield"]');
                return { imgs, hasLegacyShieldSvg: Boolean(legacySvg) };
            }"""
        )
        assert tech_crests["hasLegacyShieldSvg"] is False
        assert len(tech_crests["imgs"]) == 2
        assert tech_crests["imgs"][0]["src"] == "/static/assets/crests/carmichael_crest.jpg"
        assert tech_crests["imgs"][0]["complete"] is True and tech_crests["imgs"][0]["naturalWidth"] > 0
        assert tech_crests["imgs"][1]["src"] == "/static/assets/crests/mccormick_crest.jpg"
        assert tech_crests["imgs"][1]["complete"] is True and tech_crests["imgs"][1]["naturalWidth"] > 0
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr109_admin_tech_crests_{vp_name}.png"), full_page=False)
        _assert_clean_and_no_overflow(page, diag, f"admin_tech_crests_{vp_name}")
    finally:
        context.close()
