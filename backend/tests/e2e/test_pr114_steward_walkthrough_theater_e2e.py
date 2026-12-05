"""PR #114 Playwright E2E Sync & Telemetry Auditor for Steward Routine & All 6 Outlier / Emergency Drills.

Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. Filtering "All Scenarios (Routine + Emergency)" in the Role How-To & Visual Playbook Library to
   `Routine Operational Workflows` (14 cards) and `Outlier / Emergency Playbooks` (all 6 cards),
   confirming EVERY Routine card and ALL 6 Outlier / Emergency cards render a visible
   `▶ Launch Interactive Walkthrough` button.
2. Launching interactive Walkthrough Theater drills across Steward Routine workflows AND ALL 6
   Outlier / Emergency Playbook cards directly from the Playbook Library cards, asserting:
   - `initial_current_time < 0.25` via `window.PDEUECompanion.getWalkthroughTelemetry()`;
   - non-broken local screenshots (`naturalWidth > 0`);
   - visible in-bounds DOM-measured spotlight overlays (`#theaterSpotlightRing` inside `#theaterViewport`);
   - PR #110 flashing green Start/Play -> amber-gold Pause transport cues (`data-transport-cue`);
   - sustained interactive hold-and-resume `"Your Turn"` decision checkpoints:
     * clicking an unsafe shortcut displays a high-contrast corrective hint and stays held;
     * clicking the safe containment action marks verified and auto-resumes to the next beat;
     * clicking the discreet `Skip / Continue ➔` fallback advances cleanly without getting stuck;
   - zero console/page/HTTP/404/CDN errors and zero horizontal overflow.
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
    reason="Playwright is required for PR #114 Steward Walkthrough Theater E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr114_steward_walkthroughs"

VIEWPORTS: dict[str, dict[str, int]] = {
    "desktop_1440x900": {"width": 1440, "height": 900},
    "mobile_390x844": {"width": 390, "height": 844},
}

ALL_SIX_OUTLIER_PLAYBOOK_IDS = (
    "pb-m-outlier-halt-or-red-withdrawal",
    "pb-f-outlier-cro-r04-halt",
    "pb-t-outlier-r12-override-and-daemon-recovery",
    "pb-h-outlier-surgical-freeze-and-snapback",
    "pb-ca-outlier-r04-shtf-and-succession",
    "chief_admin_lost_device_session_revocation",
)

REPRESENTATIVE_STEWARD_ROUTINE_IDS = (
    "pb-ca-routine-tab1-tab2-executive-onboarding",
    "pb-f-routine-fiduciary-watch",
    "pb-t-routine-telemetry-r12-watch",
    "pb-h-routine-lineage-desk-watch",
    "pb-h-routine-family-tree-calculator",
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_server() -> Generator[str, None, None]:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(prefix="pdeue_pr114_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr114_e2e.db"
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
                if (/^https?:\\/\\//i.test(raw)) cdnTags.push(raw);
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


def _assert_stage_img_and_spotlight_in_bounds(page: Any, label: str) -> None:
    page.wait_for_function(
        """() => {
            const img = document.getElementById('theaterStageImg');
            return Boolean(img && img.complete && img.naturalWidth > 0);
        }"""
    )
    geom = page.evaluate(
        """() => {
            const img = document.getElementById('theaterStageImg');
            const ring = document.getElementById('theaterSpotlightRing');
            const vp = document.getElementById('theaterViewport');
            const ir = img.getBoundingClientRect();
            const rr = ring.getBoundingClientRect();
            const vr = vp.getBoundingClientRect();
            return {
                naturalWidth: img.naturalWidth,
                naturalHeight: img.naturalHeight,
                spotRectAttr: ring.getAttribute('data-spot-rect') || '',
                ringW: rr.width,
                ringH: rr.height,
                inImgBounds: rr.left >= ir.left - 4 && rr.top >= ir.top - 4 && rr.right <= ir.right + 4 && rr.bottom <= ir.bottom + 4,
                inVpBounds: rr.left >= vr.left - 4 && rr.top >= vr.top - 4 && rr.right <= vr.right + 4 && rr.bottom <= vr.bottom + 4,
            };
        }"""
    )
    assert geom["naturalWidth"] > 0 and geom["naturalHeight"] > 0, f"Broken image on {label}: {geom}"
    assert geom["ringW"] >= 4 and geom["ringH"] >= 4, f"Invisible spotlight on {label}: {geom}"
    assert geom["inImgBounds"] and geom["inVpBounds"], f"Spotlight out of bounds on {label}: {geom}"


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr114_playbook_filters_all_6_emergency_drills_and_steward_routines_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        page.goto(f"{live_server}/companion", wait_until="networkidle")
        page.locator("#tabLibraryBtn").click()
        page.wait_for_function("() => document.querySelectorAll('#playbookCardsGrid .playbook-card').length === 20")

        # 1. Verify Routine Operational Workflows filter (14 cards, every card has Launch Interactive Walkthrough)
        page.locator("#playbookScenarioFilter").select_option("routine")
        page.wait_for_function("() => document.querySelectorAll('#playbookCardsGrid .playbook-card').length === 14")
        routine_check = page.evaluate(
            """() => {
                const cards = Array.from(document.querySelectorAll('#playbookCardsGrid .playbook-card'));
                return cards.every(c => c.dataset.scenarioType === 'routine' && c.querySelector('[data-launch-playbook-walkthrough]') !== null);
            }"""
        )
        assert routine_check is True

        # 2. Verify Outlier / Emergency Playbooks filter (ALL 6 cards, each with Launch Interactive Walkthrough)
        page.locator("#playbookScenarioFilter").select_option("outlier_incident")
        page.wait_for_function("() => document.querySelectorAll('#playbookCardsGrid .playbook-card').length === 6")
        outlier_ids = page.evaluate(
            """() => Array.from(document.querySelectorAll('#playbookCardsGrid .playbook-card')).map(c => ({
                id: c.dataset.playbookId,
                wt: c.dataset.walkthroughId,
                hasBtn: Boolean(c.querySelector('[data-launch-playbook-walkthrough]')),
                btnText: (c.querySelector('[data-launch-playbook-walkthrough]')?.textContent || '').trim()
            }))"""
        )
        assert {item["id"] for item in outlier_ids} == set(ALL_SIX_OUTLIER_PLAYBOOK_IDS)
        assert all(item["hasBtn"] and "Launch Interactive Walkthrough" in item["btnText"] for item in outlier_ids)
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr114_six_emergency_cards_{vp_name}.png"), full_page=False)

        # 3. Launch EVERY ONE of the 6 Outlier / Emergency Playbook cards and audit telemetry, spotlight, & checkpoints
        for idx, pb_id in enumerate(ALL_SIX_OUTLIER_PLAYBOOK_IDS):
            card_btn = page.locator(f'article.playbook-card[data-playbook-id="{pb_id}"] [data-launch-playbook-walkthrough]').first
            card_btn.scroll_into_view_if_needed()
            card_btn.click()
            page.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
            assert "OUTLIER / EMERGENCY DRILL" in page.locator("#theaterScenarioBadge").inner_text()
            assert "Step 1 of 5" in page.locator("#theaterStepCounter").inner_text()

            # PR #110 transport cue: flashing green Play before starting
            assert page.locator("#theaterPlayPauseBtn").get_attribute("data-transport-cue") == "play"
            assert page.locator("#theaterPlayPauseBtn").evaluate("el => el.classList.contains('transport-pulse-play')")

            _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s1_{vp_name}")

            # Click Play -> transitions to flashing amber-gold Pause & records initial_current_time < 0.25
            page.locator("#theaterPlayPauseBtn").click()
            page.wait_for_timeout(180)
            assert page.locator("#theaterPlayPauseBtn").get_attribute("data-transport-cue") == "pause"
            assert page.locator("#theaterPlayPauseBtn").evaluate("el => el.classList.contains('transport-pulse-pause')")
            tel = page.evaluate("() => window.PDEUECompanion.getWalkthroughTelemetry()")
            assert tel["open"] is True
            assert tel["scenario_type"] == "outlier_incident"
            assert tel["current"]["initial_current_time"] < 0.25

            # Jump to Beat 4 (Interactive Decision Checkpoint, waitForInteraction: true) while playing.
            # With baked Studio Audio (post-541ddf6), Marcus's narration plays first and enters hold on `ended`.
            page.locator('#theaterStepDots button[data-theater-step="3"]').click()
            page.wait_for_timeout(200)
            assert "Step 4 of 5" in page.locator("#theaterStepCounter").inner_text()
            _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s4_{vp_name}")
            assert page.locator("#theaterCheckpointCard").is_visible()
            assert page.locator("#theaterDecisionGroup").is_visible()
            tel_hold = page.evaluate("() => window.PDEUECompanion.getWalkthroughTelemetry()")
            if not tel_hold["waiting_interaction"]:
                page.evaluate(
                    """() => {
                        const a = document.getElementById('theaterAudioPlayer');
                        if (a && typeof a.onended === 'function') {
                            a.pause();
                            a.onended(new Event('ended'));
                        }
                    }"""
                )
                page.wait_for_timeout(120)
                tel_hold = page.evaluate("() => window.PDEUECompanion.getWalkthroughTelemetry()")
            assert tel_hold["waiting_interaction"] is True, f"Expected interactive hold on {pb_id} Beat 4"
            assert page.locator("#theaterPlayPauseBtn").get_attribute("data-transport-cue") == "hold"

            if idx == 0:
                # Full unsafe-shortcut -> corrective hint -> safe-action -> auto-resume verification on Drill #1
                unsafe_btn = page.locator('#theaterDecisionGroup button[data-decision-safe="false"]').first
                unsafe_btn.click()
                page.wait_for_timeout(120)
                assert page.locator("#theaterDecisionFeedback").is_visible()
                assert page.locator("#theaterDecisionFeedback").evaluate("el => el.classList.contains('corrective')")
                assert "Step 4 of 5" in page.locator("#theaterStepCounter").inner_text()
                assert page.evaluate("() => window.PDEUECompanion.getWalkthroughTelemetry().checkpoint_completed") is False
                page.screenshot(path=str(SCREENSHOTS_DIR / f"pr114_emergency_corrective_hint_{vp_name}.png"), full_page=False)

                # Now choose the safe containment option -> marks verified & auto-resumes to Beat 5!
                safe_btn = page.locator('#theaterDecisionGroup button[data-decision-safe="true"]').first
                safe_btn.click()
                assert page.locator("#theaterLiveStateBanner").evaluate("el => el.classList.contains('verified')")
                page.wait_for_function("() => document.getElementById('theaterStepCounter').textContent.includes('Step 5 of 5')", timeout=4000)
                _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s5_{vp_name}")
            elif idx == 1:
                # Verify discreet Skip / Continue fallback releases interactive hold cleanly on Drill #2
                assert "Skip / Continue" in page.locator("#theaterSkipStepBtn").inner_text()
                page.locator("#theaterSkipStepBtn").click()
                page.wait_for_function("() => document.getElementById('theaterStepCounter').textContent.includes('Step 5 of 5')", timeout=3000)
                _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s5_skip_{vp_name}")
            else:
                # Verify safe decision action works cleanly on remaining drills #3-#6
                page.locator('#theaterDecisionGroup button[data-decision-safe="true"]').first.click()
                page.wait_for_function("() => document.getElementById('theaterStepCounter').textContent.includes('Step 5 of 5')", timeout=4000)
                _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s5_auto_{vp_name}")

            page.locator("#closeTheaterBtn").click()
            page.wait_for_selector("#walkthroughTheaterModal", state="hidden")

        # 4. Reset to Routine Operational Workflows and launch representative Steward Routine cards
        page.locator("#playbookScenarioFilter").select_option("routine")
        page.wait_for_function("() => document.querySelectorAll('#playbookCardsGrid .playbook-card').length === 14")
        for pb_id in REPRESENTATIVE_STEWARD_ROUTINE_IDS:
            card_btn = page.locator(f'article.playbook-card[data-playbook-id="{pb_id}"] [data-launch-playbook-walkthrough]').first
            card_btn.scroll_into_view_if_needed()
            card_btn.click()
            page.wait_for_selector("#walkthroughTheaterModal:not(.hidden)")
            assert "ROUTINE WORKFLOW" in page.locator("#theaterScenarioBadge").inner_text()
            _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_s1_{vp_name}")

            # Verify interactive Your Turn checkpoint dot exists, enter & complete it cleanly
            star_dot = page.locator("#theaterStepDots button").filter(has_text="★").first
            star_dot.click()
            page.wait_for_timeout(150)
            _assert_stage_img_and_spotlight_in_bounds(page, f"{pb_id}_interactive_{vp_name}")
            assert page.locator("#theaterCheckpointCard").is_visible()
            page.locator("#theaterCheckpointActionBtn").click()
            assert page.locator("#theaterLiveStateBanner").evaluate("el => el.classList.contains('verified')")

            if pb_id == "pb-f-routine-fiduciary-watch":
                page.screenshot(path=str(SCREENSHOTS_DIR / f"pr114_steward_routine_fiduciary_{vp_name}.png"), full_page=False)

            page.locator("#closeTheaterBtn").click()
            page.wait_for_selector("#walkthroughTheaterModal", state="hidden")

        # 5. Reset to All Scenarios (20 cards) and assert zero errors / zero overflow
        page.locator("#resetPlaybookFiltersBtn").click()
        page.wait_for_function("() => document.querySelectorAll('#playbookCardsGrid .playbook-card').length === 20")
        _assert_clean_and_no_overflow(page, diag, f"pr114_complete_{vp_name}")
    finally:
        context.close()
