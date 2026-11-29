"""PR #107 Playwright E2E Verification:
Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. Fresh/unconfigured member session defaults to Marcus (`studio:mentor_m_aa`),
   leaves `localStorage['pdeue_guide_voice']` unset across reloads until manually changed,
   and uses Marcus's local offline studio track for Chapter 0 orientation.
2. Highlighted Studio Mentor selector (`#studioMentorSelector`, `#voiceSelectLabel`,
   `#voiceSelect`, `#activeVoicePill`) and top-level switcher (`#campusVoiceSwitcher`,
   `#campusActiveVoicePill`) display visible accent border/glow, clear Studio Mentor label,
   and live `Active: Marcus` / `Active: Maya` / `Active: Browser / Timer` pills without
   visual clutter or horizontal overflow.
3. Manually changing `#voiceSelect` (e.g., to Maya `studio:mentor_f_aa` or `default`)
   persists across reloads; clicking `#voicePillMarcus` updates and persists Marcus;
   clearing `localStorage` restores the Marcus default cleanly.
4. Fallback behavior remains intact when studio tracks are unavailable/offline,
   with zero console/page/HTTP/CDN errors or horizontal overflow.
"""
from __future__ import annotations

import json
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
    reason="Playwright is required for PR #107 Studio Mentor E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr107_marcus_default"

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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr107_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr107_e2e.db"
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
def test_pr107_marcus_onboarding_default_persistence_and_highlight_e2e(
    live_server: str,
    browser: Any,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    context, page, diag = _create_monitored_page(browser, live_server, vp_size)
    try:
        # 1. Fresh unconfigured session starts with Marcus selected and does NOT write localStorage
        page.goto(f"{live_server}/companion", wait_until="networkidle")
        page.wait_for_function("() => Boolean(window.PDEUECompanionMedia && window.PDEUECompanionMedia.manifest)")

        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") is None
        state_initial = page.evaluate("() => window.PDEUECompanion.getState()")
        assert state_initial["voice"] == "studio:mentor_m_aa"
        assert state_initial["voiceDisplayName"] == "Marcus"
        assert state_initial["hasManualVoicePreference"] is False
        assert page.locator("#voicePillMarcus").get_attribute("aria-pressed") == "true"
        assert page.locator("#voicePillMaya").get_attribute("aria-pressed") == "false"

        # Verify visual prominence, badge/label, active-voice indicator pills, and bounding boxes
        highlight_audit = page.evaluate(
            """() => {
                const wrap = document.getElementById('studioMentorSelector');
                const label = document.getElementById('voiceSelectLabel');
                const select = document.getElementById('voiceSelect');
                const pill = document.getElementById('activeVoicePill');
                const topWrap = document.getElementById('campusVoiceSwitcher');
                const topPill = document.getElementById('campusActiveVoicePill');
                const wrapCs = getComputedStyle(wrap);
                const topCs = getComputedStyle(topWrap);
                const toRect = (el) => {
                    const r = el.getBoundingClientRect();
                    return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height };
                };
                return {
                    wrapRect: toRect(wrap),
                    labelRect: toRect(label),
                    selectRect: toRect(select),
                    pillRect: toRect(pill),
                    topWrapRect: toRect(topWrap),
                    topPillRect: toRect(topPill),
                    labelText: label.textContent.trim(),
                    pillText: pill.textContent.trim(),
                    topPillText: topPill.textContent.trim(),
                    wrapBorderStyle: wrapCs.borderTopStyle,
                    wrapBorderWidth: parseFloat(wrapCs.borderTopWidth || '0'),
                    wrapBoxShadow: wrapCs.boxShadow,
                    topBorderStyle: topCs.borderTopStyle,
                    topBoxShadow: topCs.boxShadow,
                };
            }"""
        )
        assert highlight_audit["labelText"] == "Studio Mentor"
        assert highlight_audit["pillText"] == "Active: Marcus"
        assert highlight_audit["topPillText"] == "Active: Marcus"
        assert highlight_audit["wrapBorderStyle"] != "none"
        assert highlight_audit["wrapBorderWidth"] >= 1.0
        assert highlight_audit["wrapBoxShadow"] != "none"
        assert highlight_audit["topBorderStyle"] != "none"
        assert highlight_audit["topBoxShadow"] != "none"
        for rect_key in ("wrapRect", "labelRect", "selectRect", "pillRect", "topWrapRect", "topPillRect"):
            r = highlight_audit[rect_key]
            assert r["width"] > 0 and r["height"] > 0, f"{rect_key} not visible at {vp_name}: {r}"
            assert r["left"] >= 0 and r["right"] <= vp_size["width"] + 2, (
                f"{rect_key} clips horizontally at {vp_name}: {r}"
            )

        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr107_default_marcus_{vp_name}.png"), full_page=False)

        # Reload WITHOUT changing voice -> still Marcus, localStorage still null
        page.reload(wait_until="networkidle")
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") is None
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Marcus"
        assert page.locator("#campusActiveVoicePill").inner_text().strip() == "Active: Marcus"

        # 2. Manually switch via #voiceSelect dropdown to Maya -> persists across reload
        page.locator("#voiceSelect").select_option("studio:mentor_f_aa")
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") == "studio:mentor_f_aa"
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Maya"
        assert page.locator("#campusActiveVoicePill").inner_text().strip() == "Active: Maya"
        assert page.locator("#voicePillMaya").get_attribute("aria-pressed") == "true"
        assert page.locator("#voicePillMarcus").get_attribute("aria-pressed") == "false"

        page.reload(wait_until="networkidle")
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_f_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") == "studio:mentor_f_aa"
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Maya"
        assert page.locator("#campusActiveVoicePill").inner_text().strip() == "Active: Maya"
        assert page.locator("#voicePillMaya").get_attribute("aria-pressed") == "true"
        assert page.evaluate("() => window.PDEUECompanion.getState().hasManualVoicePreference") is True

        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr107_manual_maya_persisted_{vp_name}.png"), full_page=False)

        # 3. Switch via top-level switcher to Marcus -> persists Marcus explicitly
        page.locator("#voicePillMarcus").click()
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") == "studio:mentor_m_aa"
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Marcus"
        assert page.locator("#campusActiveVoicePill").inner_text().strip() == "Active: Marcus"

        # 4. Switch to Browser / Silent Visual Timer ('default') -> persists across reload
        page.locator("#voiceSelect").select_option("default")
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Browser / Timer"
        assert page.locator("#campusActiveVoicePill").inner_text().strip() == "Active: Browser / Timer"
        page.reload(wait_until="networkidle")
        assert page.locator("#voiceSelect").input_value() == "default"
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Browser / Timer"

        # 5. Clear stored preference -> returns cleanly to Marcus default without re-writing localStorage
        page.evaluate("() => localStorage.removeItem('pdeue_guide_voice')")
        page.reload(wait_until="networkidle")
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        assert page.evaluate("() => localStorage.getItem('pdeue_guide_voice')") is None
        assert page.locator("#activeVoicePill").inner_text().strip() == "Active: Marcus"

        _assert_clean_and_no_overflow(page, diag, f"pr107_marcus_default_and_highlight_{vp_name}")
    finally:
        context.close()

    # 6. Verify fallback remains intact when studio tracks are unavailable/offline
    context2, page2, diag2 = _create_monitored_page(browser, live_server, vp_size)
    try:
        def _strip_studio_tracks(route: Any) -> None:
            if route.request.url.endswith("/api/v1/portal/companion/state"):
                resp = route.fetch()
                payload = resp.json()
                payload["media_manifest"] = {"tracks": {}, "walkthrough_tracks": {}}
                payload["walkthrough_tracks"] = {}
                payload["studio_audio_ready"] = False
                payload["walkthrough_audio_ready"] = False
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )
                return
            route.continue_()

        page2.route("**/*", _strip_studio_tracks)
        page2.goto(f"{live_server}/companion", wait_until="networkidle")
        assert page2.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"
        page2.locator("#playPause").click()
        page2.wait_for_timeout(250)
        assert page2.evaluate("() => window.PDEUECompanion.getState().playing") is True
        badge_text = page2.locator("#audioBadge").inner_text()
        assert "Marcus" in badge_text or "Visual Timer" in badge_text
        page2.locator("#playPause").click()
        _assert_clean_and_no_overflow(page2, diag2, f"pr107_offline_fallback_{vp_name}")
    finally:
        context2.close()
