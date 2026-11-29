"""PR #108 Playwright E2E Verification:
Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. `/home` entry CTA ("Start Guided Onboarding with Marcus") launches `/companion?onboarding=1`
   directly at Lesson 1 (Family Tree -> Family Hearth -> Personal Account) with Marcus active
   by default (PR #107 preserved).
2. Natural Deep-Dive Jump-Off panel (`#onboardingJumpOffPanel`) immediately follows Lesson 1:
   - `[Explore Deep Dive ➔]` opens the Deep-Dive lesson with a persistent `[← Return to Onboarding]`
     button that restores the exact step index without losing progress.
   - `[Continue Onboarding ➔]` proceeds uninterrupted into Lesson 2 (Chapters 0-6) and Lesson 3
     (Plain-English Comprehension Check & Stewardship L1 Certification unlock).
3. Pulsing gold-cyan `.beat-spotlight` beacon with visible "Look Here" badge and smooth
   `scrollIntoView({ behavior: 'smooth', block: 'center' })` auto-centering on both Campus
   beats and Onboarding steps.
4. 3-second comprehension pause after step audio finishes, with visible countdown progress bar,
   Pause/Resume freezing/resuming the countdown, Wait-for-Me (Manual Next) hold toggle, and
   instant `[Continue Now ➔]` advancement.
5. Dedicated single-purpose transport controls: `Pause / Resume`, `Replay (-10s)` with `.vtt`
   caption re-sync, `Restart Step`, `Restart Full Onboarding` (with inline confirmation guard),
   and `✕ Save & Exit` + `▶ Resume Onboarding (Step X of Y)` persistence across `/companion` and `/home`.
6. Clarified AI-governed, $25,000 FBO sweep, Vesting placeholder, and FSAP sponsor-return copy
   render cleanly with zero `\\bcalm(?:ly)?\\b` violations, zero console/page/HTTP/CDN errors,
   and zero horizontal overflow.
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
    reason="Playwright is required for PR #108 Unified Onboarding Theater E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr108_unified_onboarding"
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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr108_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr108_e2e.db"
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
def test_pr108_unified_onboarding_lesson1_jumpoff_choreography_and_transport_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        # 1. Start on /home -> verify Guided Onboarding CTA & clarified AI-governed Personal Account copy
        page.goto(f"{live_server}/home", wait_until="networkidle")
        assert "Start Guided Onboarding with Marcus" in page.locator("#homeStartOnboardingBtn").inner_text()
        assert "Advanced Artificial Intelligence governed software" in page.locator("#doorwayMyAccount").inner_text()
        _assert_clean_and_no_overflow(page, diag, f"home_entry_{vp_name}")

        # Install scrollIntoView spy on next navigation to verify smooth auto-centering
        page.add_init_script(
            """(() => {
                window.__scrollCalls = [];
                const orig = Element.prototype.scrollIntoView;
                Element.prototype.scrollIntoView = function(opts) {
                    window.__scrollCalls.push({
                        id: this.id || this.tagName,
                        behavior: opts && opts.behavior ? opts.behavior : null,
                        block: opts && opts.block ? opts.block : null,
                    });
                    return orig.apply(this, arguments);
                };
            })();"""
        )

        # Click /home Guided Onboarding CTA -> opens /companion?onboarding=1 directly at Lesson 1 Step 1
        page.locator("#homeStartOnboardingBtn").click()
        page.wait_for_selector("#unifiedOnboardingModal:not(.hidden)")
        page.wait_for_function("() => Boolean(window.PDEUECompanionMedia && window.PDEUECompanionMedia.manifest)")

        # Verify PR #107 Marcus default preserved & localStorage voice key still unset
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") is None
        assert "Active: Marcus" in page.locator("#onboardingHeaderActiveVoicePill").inner_text()

        # Verify Lesson 1 starts FIRST with Family Tree (/community/heritage/tree)
        assert "Stage 1 of 3 · Step 1 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert "/community/heritage/tree" in page.locator("#onboardingPortalBadge").inner_text()
        assert "Look Here" in page.locator("#onboardingLookHereBadge").inner_text()
        assert page.locator("#onboardingLookHereBadge").is_visible()

        # Verify auto-center scrollIntoView({ behavior: 'smooth', block: 'center' }) was called
        scroll_calls = page.evaluate("() => window.__scrollCalls || []")
        assert any(
            c.get("behavior") == "smooth" and c.get("block") == "center" for c in scroll_calls
        ), f"Expected smooth center scrollIntoView call, got {scroll_calls}"

        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr108_onboarding_lesson1_{vp_name}.png"), full_page=False)

        # Advance through Lesson 1: Step 2 (Family Hearth /community) & Step 3 (Personal Account /member)
        page.locator("#onboardingNextStepBtn").click()
        assert "Stage 1 of 3 · Step 2 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert "/community" in page.locator("#onboardingPortalBadge").inner_text()
        assert "100% Principal + Variable Realized Pool Participation" in page.locator("#onboardingLaymanText").inner_text()

        page.locator("#onboardingNextStepBtn").click()
        assert "Stage 1 of 3 · Step 3 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert "/member" in page.locator("#onboardingPortalBadge").inner_text()
        assert "Advanced Artificial Intelligence governed software" in page.locator("#onboardingLaymanText").inner_text()

        # Step 4: Natural Deep-Dive Jump-Off Point immediately after Lesson 1
        page.locator("#onboardingNextStepBtn").click()
        assert "Stage 1 of 3 · Step 4 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert page.locator("#onboardingJumpOffPanel").is_visible()
        assert page.locator("#onboardingExploreDeepDiveBtn").is_visible()
        assert page.locator("#onboardingContinueToLesson2Btn").is_visible()
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr108_onboarding_jumpoff_{vp_name}.png"), full_page=False)

        # 2. Click [Explore Deep Dive ➔] -> opens Deep-Dive with persistent [← Return to Onboarding]
        page.locator("#onboardingExploreDeepDiveBtn").click()
        page.wait_for_selector("#deepDiveStage:not(.hidden)")
        assert not page.locator("#unifiedOnboardingModal").is_visible()
        assert page.locator("#returnToOnboardingBanner").is_visible()
        assert "Return to Onboarding" in page.locator("#returnToOnboardingBtn").inner_text()
        assert "100% Principal + Variable Realized Pool Participation" in page.locator("#deepDiveStage").inner_text()
        _assert_clean_and_no_overflow(page, diag, f"deep_dive_jumpoff_{vp_name}")

        # Click [← Return to Onboarding] -> returns to exact saved step index (Step 4 of 12)
        page.locator("#returnToOnboardingBtn").click()
        page.wait_for_selector("#unifiedOnboardingModal:not(.hidden)")
        assert "Stage 1 of 3 · Step 4 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert page.evaluate("() => window.PDEUECompanion.getOnboardingState().stepIndex") == 3
        assert page.locator("#onboardingJumpOffPanel").is_visible()

        # 3. Click [Continue Onboarding ➔] -> proceeds uninterrupted directly into Lesson 2 (Step 5 of 12)
        page.locator("#onboardingContinueToLesson2Btn").click()
        assert "Stage 2 of 3 · Step 5 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert not page.locator("#onboardingJumpOffPanel").is_visible()

        # 4. Verify 3-second comprehension pause, Pause/Resume freezing countdown, Wait-for-Me, and Continue Now
        page.locator("#onboardingPlayPauseBtn").click()
        page.wait_for_function("() => window.PDEUECompanion.getOnboardingState().playing === true")
        assert "Pause" in page.locator("#onboardingPlayPauseBtn").inner_text()

        # Trigger audio ended on Step 5 -> starts 3-second comprehension pause bar
        page.evaluate(
            """() => {
                const a = document.getElementById('onboardingAudioPlayer');
                if (a && typeof a.onended === 'function') a.onended();
            }"""
        )
        page.wait_for_selector("#onboardingPauseBar:not(.hidden)")
        pause_st = page.evaluate("() => window.PDEUECompanion.getOnboardingState().pauseState")
        assert pause_st["state"] == "counting"
        assert pause_st["durationMs"] == 3000

        # Pause during countdown -> freezes countdown cleanly; Resume continues
        page.locator("#onboardingPlayPauseBtn").click()
        assert "Resume" in page.locator("#onboardingPlayPauseBtn").inner_text()
        frozen_st = page.evaluate("() => window.PDEUECompanion.getOnboardingState().pauseState")
        assert frozen_st["state"] == "paused"
        rem_frozen = frozen_st["remainingMs"]
        page.wait_for_timeout(250)
        assert page.evaluate("() => window.PDEUECompanion.getOnboardingState().pauseState.remainingMs") == rem_frozen

        # Resume countdown, then toggle Wait-for-Me (Manual Next) -> switches to waiting_manual hold
        page.locator("#onboardingPlayPauseBtn").click()
        assert page.evaluate("() => window.PDEUECompanion.getOnboardingState().pauseState.state") == "counting"
        page.locator("#onboardingWaitForMeBarToggle").check()
        assert page.evaluate("() => window.PDEUECompanion.getOnboardingState().pauseState.state") == "waiting_manual"
        assert "Wait for Me Active" in page.locator("#onboardingPauseLabel").inner_text()

        # Click [Continue Now ➔] -> advances immediately to Step 6 of 12
        page.locator("#onboardingContinueNowBtn").click()
        assert "Stage 2 of 3 · Step 6 of 12" in page.locator("#onboardingStageBadge").inner_text()
        page.locator("#onboardingWaitForMeBarToggle").uncheck()

        # 5. Verify Replay (-10s) rewinds currentTime and syncs VTT captions + Restart Step
        page.evaluate(
            """() => {
                const a = document.getElementById('onboardingAudioPlayer');
                if (a) {
                    try { a.currentTime = 14; } catch (_e) {}
                }
            }"""
        )
        before_rewind = page.evaluate("() => document.getElementById('onboardingAudioPlayer').currentTime || 0")
        page.locator("#onboardingRewind10Btn").click()
        after_rewind = page.evaluate("() => document.getElementById('onboardingAudioPlayer').currentTime || 0")
        assert after_rewind <= max(0.0, before_rewind - 9.0) + 0.5
        assert page.locator("#onboardingTranscript").inner_text().strip() != ""

        page.locator("#onboardingRestartStepBtn").click()
        assert "Stage 2 of 3 · Step 6 of 12" in page.locator("#onboardingStageBadge").inner_text()

        # Stop playback cleanly before stepping through clarified copy checks
        if page.evaluate("() => window.PDEUECompanion.getOnboardingState().playing"):
            page.locator("#onboardingPlayPauseBtn").click()

        # Step to Chapter 4 ($25k FBO sweep + Vesting placeholder) & Chapter 5 (FSAP Sponsor Return) & Lesson 3
        for _ in range(3):
            page.locator("#onboardingNextStepBtn").click()
        assert "Stage 2 of 3 · Step 9 of 12" in page.locator("#onboardingStageBadge").inner_text()
        ch4_note = page.locator("#onboardingLaymanText").inner_text()
        assert "separate bank account owned for the member's benefit" in ch4_note
        assert "vesting release schedules for seeded accounts" in ch4_note

        page.locator("#onboardingNextStepBtn").click()
        assert "Stage 2 of 3 · Step 10 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert "100% Principal + Variable Realized Pool Participation" in page.locator("#onboardingLaymanText").inner_text()

        # Advance to Lesson 3 (Step 12 of 12) and verify Comprehension Check panel
        page.locator("#onboardingNextStepBtn").click()
        page.locator("#onboardingNextStepBtn").click()
        assert "Stage 3 of 3 · Step 12 of 12" in page.locator("#onboardingStageBadge").inner_text()
        assert page.locator("#onboardingQuizPanel").is_visible()

        # 6. Test Restart Full Onboarding confirmation guard (Cancel preserves progress; Confirm resets to Step 1)
        page.locator("#onboardingRestartFullBtn").click()
        assert page.locator("#onboardingRestartConfirmWrap").is_visible()
        page.locator("#onboardingRestartConfirmCancelBtn").click()
        assert not page.locator("#onboardingRestartConfirmWrap").is_visible()
        assert "Stage 3 of 3 · Step 12 of 12" in page.locator("#onboardingStageBadge").inner_text()

        page.locator("#onboardingRestartFullBtn").click()
        page.locator("#onboardingRestartConfirmYesBtn").click()
        assert "Stage 1 of 3 · Step 1 of 12" in page.locator("#onboardingStageBadge").inner_text()

        # 7. Move to Step 6, click [✕ Save & Exit], verify Resume CTA on BOTH /companion and /home
        for _ in range(5):
            page.locator("#onboardingNextStepBtn").click()
        assert "Stage 2 of 3 · Step 6 of 12" in page.locator("#onboardingStageBadge").inner_text()
        page.locator("#onboardingSaveExitBtn").click()
        assert not page.locator("#unifiedOnboardingModal").is_visible()
        assert "Resume Onboarding (Step 6 of 12)" in page.locator("#startUnifiedOnboardingBtn").inner_text()

        # Verify Campus Simulator pulsing .beat-spotlight + Look Here badge + auto-centering
        page.locator("#tabSimulatorBtn").click()
        page.evaluate("() => { window.__scrollCalls = []; }")
        page.locator("#nextBeatBtn").click()
        page.wait_for_timeout(150)
        spot_audit = page.evaluate(
            """() => {
                const spot = document.querySelector('.beat-spotlight');
                const badge = document.getElementById('activeLookHereBadge');
                const cs = spot ? getComputedStyle(spot) : null;
                return {
                    hasSpot: Boolean(spot),
                    animName: cs ? cs.animationName : '',
                    badgeText: badge ? badge.textContent.trim() : '',
                    scrollCalls: window.__scrollCalls || [],
                };
            }"""
        )
        assert spot_audit["hasSpot"] is True
        assert "spotlightBeaconPulse" in spot_audit["animName"]
        assert "Look Here" in spot_audit["badgeText"]
        assert any(
            c.get("behavior") == "smooth" and c.get("block") == "center"
            for c in spot_audit["scrollCalls"]
        )
        _assert_clean_and_no_overflow(page, diag, f"campus_after_save_exit_{vp_name}")

        # Navigate back to /home and verify persisted Resume Onboarding CTA
        page.goto(f"{live_server}/home", wait_until="networkidle")
        assert "Resume Onboarding (Step 6 of 12)" in page.locator("#homeStartOnboardingBtn").inner_text()
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr108_home_resume_cta_{vp_name}.png"), full_page=False)
        _assert_clean_and_no_overflow(page, diag, f"home_resume_cta_{vp_name}")

        # Clicking Resume CTA on /home reopens onboarding directly at Step 6 of 12
        page.locator("#homeStartOnboardingBtn").click()
        page.wait_for_selector("#unifiedOnboardingModal:not(.hidden)")
        assert "Stage 2 of 3 · Step 6 of 12" in page.locator("#onboardingStageBadge").inner_text()
        _assert_clean_and_no_overflow(page, diag, f"onboarding_resumed_{vp_name}")

        # 8. Check /community Charter clarified FSAP copy & clean render
        page.goto(f"{live_server}/community", wait_until="networkidle")
        page.locator('.tab[data-tab="charter"]').click()
        assert "100% Principal + Variable Realized Pool Participation" in page.locator("#charter").inner_text()
        _assert_clean_and_no_overflow(page, diag, f"community_charter_{vp_name}")
    finally:
        context.close()
