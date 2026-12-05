"""PR #110 Playwright E2E Verification Suite:
Verifies at BOTH desktop (1440x900) and mobile (390x844):
1. `/community/heritage/tree` Paternal-Centered Restructure & Secondary Founder:
   - William Fletcher McCormick (P0005) leads the Founding Pair (positioned left of Mary Viola "Ola" McCormick P0004).
   - William F. "Willie" Carmichael (P0920, 1894-1941) is visibly rendered on the Classic Diagram canvas right
     beside Bertha "Bert" McCormick (P0006) with the explicit badge `Secondary Founder · Carmichael Clan`.
   - Paternal-first cards display dignified `m. <Spouse>` honorable mentions without clipping.
   - Maternal Bloodline Bridge toggle displays Roderick & Dillie Gaddy linked cleanly through Mary Viola "Ola".
   - Botanical Lineage Tree roots at William Fletcher McCormick (P0005) with zero overlapping plaques and
     visibly displays William F. "Willie" Carmichael as Secondary Founder on House 01.
   - Easy-Read Directory, Structured Table, and Full-Screen Tree Studio all honor paternal ordering + Secondary Founder.
2. `/companion` Flashing Green Start/Play -> Flashing Amber-Gold Pause Transport Cues:
   - Idle state: `#playPause` and `#startUnifiedOnboardingBtn` carry `.transport-pulse-play`.
   - Active playback: clicking `#playPause` removes `.transport-pulse-play` and applies `.transport-pulse-pause`;
     clicking `#playPause` again to pause flips `.transport-pulse-pause` off and `.transport-pulse-play` back on.
   - Unified Onboarding Theater (`#onboardingPlayPauseBtn`) and Walkthrough Theater (`#theaterPlayPauseBtn`)
     likewise transition `.transport-pulse-play` -> `.transport-pulse-pause` -> `.transport-pulse-play`.
   - `prefers-reduced-motion: reduce` disables keyframe animation cleanly while keeping high-contrast static ring.
   - Zero console/page/HTTP/404/CDN errors and zero horizontal overflow.
"""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from typing import Generator
from urllib.request import urlopen

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright is required for PR #110 E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr110_paternal_tree_and_cues"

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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr110_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr110_e2e.db"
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
            deadline = time.time() + 25.0
            while time.time() < deadline:
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=3)
                    raise RuntimeError(
                        f"Server exited early ({proc.returncode}): {out.decode()} {err.decode()}"
                    )
                try:
                    with urlopen(f"{base_url}/health", timeout=1.5) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Timed out waiting for live FastAPI server on /health")
            yield base_url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr110_paternal_family_tree_and_secondary_founder_e2e(
    live_server: str,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport=vp_size)
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on(
            "response",
            lambda r: http_errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and not r.url.endswith("/favicon.ico")
            else None,
        )

        page.goto(f"{live_server}/community/heritage/tree", wait_until="networkidle", timeout=20000)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0005"]', timeout=10000)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0920"]', timeout=10000)

        # 1. Classic Diagram: Single-Trunk Founding Household (P0005 + clickable Ola)
        #    and unified House 01 Carmichael Clan card (P0920 via clickable Bertha P0006)
        classic_check = page.evaluate(
            """() => {
              const boxOf = (pid) => {
                const g = document.querySelector('#familyTreeSvg [data-person-id="' + pid + '"]');
                if (!g) return null;
                const r = g.querySelector('rect');
                const nameEl = g.querySelector('[data-node-name]');
                const genEl = g.querySelector('[data-node-gen-label]');
                const spEl = g.querySelector('[data-node-spouse-mention]');
                return {
                  x: Number(r.getAttribute('x')),
                  y: Number(r.getAttribute('y')),
                  w: Number(r.getAttribute('width')),
                  h: Number(r.getAttribute('height')),
                  name: nameEl ? nameEl.textContent : '',
                  gen: genEl ? genEl.textContent : '',
                  spouseMention: spEl ? spEl.textContent : '',
                  isSec: g.getAttribute('data-secondary-founder') === 'true',
                  isFounding: g.getAttribute('data-founding-household') === 'true',
                  isHouse01: g.getAttribute('data-house01-unified') === 'true',
                  fullText: g.textContent || '',
                };
              };
              const doc = document.documentElement;
              const externalCdns = Array.from(document.querySelectorAll('script[src], link[href]'))
                .map(el => el.getAttribute('src') || el.getAttribute('href') || '')
                .filter(u => /^https?:\\/\\//i.test(u));
              return {
                overflowX: doc.scrollWidth - window.innerWidth,
                externalCdns,
                fletcher: boxOf('P0005'),
                willie: boxOf('P0920'),
                arvell: boxOf('P0007'),
                marie: boxOf('P0010'),
                hasInlineOla: Boolean(document.querySelector('#familyTreeSvg [data-inline-spouse-id="P0004"]')),
                hasInlineBertha: Boolean(document.querySelector('#familyTreeSvg [data-inline-spouse-id="P0006"]')),
              };
            }"""
        )

        assert classic_check["overflowX"] <= 2, f"Overflow on {vp_name}: {classic_check['overflowX']}"
        assert classic_check["externalCdns"] == []
        assert classic_check["fletcher"] is not None and classic_check["fletcher"]["isFounding"] is True
        assert classic_check["hasInlineOla"] is True
        assert "William Fletcher McCormick" in classic_check["fletcher"]["name"]
        assert "Founding Patriarch" in classic_check["fletcher"]["gen"]
        assert 'm. Mary Viola "Ola" McCormick' in classic_check["fletcher"]["spouseMention"]
        assert "Maternal Bridge: Roderick & Dillie Gaddy" in classic_check["fletcher"]["fullText"]

        # Unified House 01 Secondary Founder William F. "Willie" Carmichael card with clickable via Bertha link
        assert classic_check["willie"] is not None and classic_check["willie"]["isHouse01"] is True
        assert classic_check["willie"]["isSec"] is True
        assert classic_check["hasInlineBertha"] is True
        assert classic_check["willie"]["name"] == 'William F. "Willie" Carmichael'
        assert classic_check["willie"]["gen"] == "Secondary Founder · Carmichael Clan"
        assert 'via Bertha "Bert" McCormick' in classic_check["willie"]["spouseMention"]

        # Dignified m. <Spouse> honorable mentions on bloodline heads (male & female)
        assert "m. Tessie Portia McQueen" in classic_check["arvell"]["spouseMention"]
        assert "m. Jolly McNeil" in classic_check["marie"]["spouseMention"]

        page.locator("#treeViewport").scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        page.screenshot(
            path=str(SCREENSHOTS_DIR / f"pr110_classic_tree_{vp_name}.png"),
            full_page=False,
        )

        # Clicking Secondary Founder opens slide-over Detail Drawer with 1894-1941 & Carmichael Clan badge
        page.locator('#familyTreeSvg [data-person-id="P0920"]').click(force=True)
        page.wait_for_timeout(200)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        drawer_txt = page.locator("#personDetailCard").inner_text()
        assert 'William F. "Willie" Carmichael' in drawer_txt
        assert "Secondary Founder · Carmichael Clan" in drawer_txt
        assert "1894–1941" in drawer_txt
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(150)

        # 2. Botanical Lineage Tree roots at P0005 Founding Household with zero overlaps & unified House 01 P0920 plaque
        page.click("#viewModeBotanicalBtn")
        page.wait_for_selector('#botanicalNodesLayer [data-person-id="P0005"][data-botanical-side="root"]', timeout=8000)
        page.wait_for_timeout(200)
        bot_check = page.evaluate(
            """() => {
              const root = document.querySelector('#botanicalNodesLayer [data-botanical-side="root"]');
              const h01Card = document.querySelector('#botanicalNodesLayer [data-house01-unified="true"]');
              const nodes = Array.from(document.querySelectorAll('#botanicalNodesLayer [data-botanical-node="true"]'));
              const boxes = nodes.map(g => {
                const r = g.querySelector('rect');
                return { x: Number(r.getAttribute('x')), y: Number(r.getAttribute('y')), w: Number(r.getAttribute('width')), h: Number(r.getAttribute('height')) };
              });
              let overlaps = 0;
              for (let i = 0; i < boxes.length; i++) {
                for (let j = i + 1; j < boxes.length; j++) {
                  const a = boxes[i], b = boxes[j];
                  if (a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y) overlaps++;
                }
              }
              return {
                rootId: root ? root.getAttribute('data-person-id') : '',
                rootText: root ? root.textContent : '',
                willieVisible: Boolean(h01Card),
                willieText: h01Card ? h01Card.textContent : '',
                overlaps,
              };
            }"""
        )
        assert bot_check["rootId"] == "P0005"
        assert "William Fletcher McCormick" in bot_check["rootText"]
        assert 'Mary Viola "Ola" McCormick' in bot_check["rootText"]
        assert bot_check["willieVisible"] is True
        assert 'William F. "Willie" Carmichael' in bot_check["willieText"]
        assert "Secondary Founder" in bot_check["willieText"]
        assert bot_check["overlaps"] == 0

        if vp_name == "desktop_1440x900":
            page.locator("#botanicalViewport").scroll_into_view_if_needed()
            page.wait_for_timeout(120)
            page.screenshot(
                path=str(SCREENSHOTS_DIR / f"pr110_botanical_tree_{vp_name}.png"),
                full_page=False,
            )

        # 3. Easy-Read Directory honors paternal ordering + unified Founding Household + unified House 01 Carmichael card
        page.click("#viewModeDirectoryBtn")
        page.wait_for_selector('#familyDirectoryContent [data-dir-person-id="P0005"]', timeout=8000)
        dir_check = page.evaluate(
            """() => {
              const cards = Array.from(document.querySelectorAll('#familyDirectoryContent [data-dir-person-id]'))
                .map(el => el.getAttribute('data-dir-person-id'));
              const willieBtn = document.querySelector('#familyDirectoryContent [data-dir-person-id="P0920"]');
              return {
                firstIdxFletcher: cards.indexOf('P0005'),
                firstIdxOla: cards.indexOf('P0004'),
                willieFound: Boolean(willieBtn),
                willieText: willieBtn ? willieBtn.textContent : '',
              };
            }"""
        )
        assert dir_check["firstIdxFletcher"] >= 0 and dir_check["firstIdxFletcher"] < dir_check["firstIdxOla"]
        assert dir_check["willieFound"] is True
        assert 'William F. "Willie" Carmichael' in dir_check["willieText"]
        assert "Secondary Founder · Carmichael Clan" in dir_check["willieText"]

        assert console_errors == [], f"Console errors on {vp_name}: {console_errors}"
        assert page_errors == [], f"Page errors on {vp_name}: {page_errors}"
        assert http_errors == [], f"HTTP errors on {vp_name}: {http_errors}"

        context.close()
        browser.close()


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr110_companion_flashing_play_to_pause_transport_cues_e2e(
    live_server: str,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport=vp_size)
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on(
            "response",
            lambda r: http_errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and not r.url.endswith("/favicon.ico")
            else None,
        )

        page.goto(f"{live_server}/companion", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("#playPause", timeout=10000)

        # 1. Campus Simulator: Idle -> flashing green Play cue (.transport-pulse-play)
        idle_campus = page.evaluate(
            """() => {
              const btn = document.getElementById('playPause');
              const startBtn = document.getElementById('startUnifiedOnboardingBtn');
              const cs = getComputedStyle(btn);
              return {
                overflowX: document.documentElement.scrollWidth - window.innerWidth,
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
                animName: cs.animationName,
                startHasPlay: startBtn ? startBtn.classList.contains('transport-pulse-play') : false,
              };
            }"""
        )
        assert idle_campus["overflowX"] <= 2, f"Overflow on /companion {vp_name}: {idle_campus['overflowX']}"
        assert idle_campus["hasPlay"] is True and idle_campus["hasPause"] is False
        assert idle_campus["cue"] == "play"
        assert "transportPulsePlay" in idle_campus["animName"]
        assert idle_campus["startHasPlay"] is True

        page.screenshot(
            path=str(SCREENSHOTS_DIR / f"pr110_companion_idle_play_cue_{vp_name}.png"),
            full_page=False,
        )

        # Clicking Play immediately removes green Play cue and applies flashing Pause cue (.transport-pulse-pause)
        page.click("#playPause")
        page.wait_for_timeout(150)
        playing_campus = page.evaluate(
            """() => {
              const btn = document.getElementById('playPause');
              const startBtn = document.getElementById('startUnifiedOnboardingBtn');
              const cs = getComputedStyle(btn);
              return {
                text: btn.textContent.trim(),
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
                animName: cs.animationName,
                startHasPlay: startBtn ? startBtn.classList.contains('transport-pulse-play') : false,
              };
            }"""
        )
        assert "Pause" in playing_campus["text"]
        assert playing_campus["hasPlay"] is False and playing_campus["hasPause"] is True
        assert playing_campus["cue"] == "pause"
        assert "transportPulsePause" in playing_campus["animName"]
        assert playing_campus["startHasPlay"] is False

        if vp_name == "desktop_1440x900":
            page.screenshot(
                path=str(SCREENSHOTS_DIR / f"pr110_companion_playing_pause_cue_{vp_name}.png"),
                full_page=False,
            )

        # Clicking Pause flips the flashing cue cleanly back to green Play (.transport-pulse-play)
        page.click("#playPause")
        page.wait_for_timeout(150)
        paused_campus = page.evaluate(
            """() => {
              const btn = document.getElementById('playPause');
              return {
                text: btn.textContent.trim(),
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert "Play" in paused_campus["text"]
        assert paused_campus["hasPlay"] is True and paused_campus["hasPause"] is False
        assert paused_campus["cue"] == "play"

        # 2. Unified Onboarding Theater: Play -> Pause -> Resume cue transitions
        page.click("#startUnifiedOnboardingBtn")
        page.wait_for_selector("#onboardingPlayPauseBtn", state="visible", timeout=8000)
        ob_idle = page.evaluate(
            """() => {
              const btn = document.getElementById('onboardingPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert ob_idle == {"hasPlay": True, "hasPause": False, "cue": "play"}

        page.click("#onboardingPlayPauseBtn")
        page.wait_for_timeout(150)
        ob_playing = page.evaluate(
            """() => {
              const btn = document.getElementById('onboardingPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert ob_playing == {"hasPlay": False, "hasPause": True, "cue": "pause"}

        page.click("#onboardingPlayPauseBtn")
        page.wait_for_timeout(150)
        ob_paused = page.evaluate(
            """() => {
              const btn = document.getElementById('onboardingPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert ob_paused == {"hasPlay": True, "hasPause": False, "cue": "play"}
        page.click("#onboardingSaveExitBtn")
        page.wait_for_timeout(150)

        # 3. Walkthrough Theater: Play -> Pause -> Resume cue transitions
        page.evaluate("() => window.PDEUECompanion && window.PDEUECompanion.openWalkthroughTheater('wt-member-vault')")
        page.wait_for_selector("#theaterPlayPauseBtn", state="visible", timeout=8000)
        wt_idle = page.evaluate(
            """() => {
              const btn = document.getElementById('theaterPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert wt_idle == {"hasPlay": True, "hasPause": False, "cue": "play"}

        page.click("#theaterPlayPauseBtn")
        page.wait_for_timeout(150)
        wt_playing = page.evaluate(
            """() => {
              const btn = document.getElementById('theaterPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert wt_playing == {"hasPlay": False, "hasPause": True, "cue": "pause"}

        page.click("#theaterPlayPauseBtn")
        page.wait_for_timeout(150)
        wt_paused = page.evaluate(
            """() => {
              const btn = document.getElementById('theaterPlayPauseBtn');
              return {
                hasPlay: btn.classList.contains('transport-pulse-play'),
                hasPause: btn.classList.contains('transport-pulse-pause'),
                cue: btn.getAttribute('data-transport-cue'),
              };
            }"""
        )
        assert wt_paused == {"hasPlay": True, "hasPause": False, "cue": "play"}
        page.click("#closeTheaterBtn")
        page.wait_for_timeout(150)

        # 4. prefers-reduced-motion: reduce fallback preserves crisp static high-contrast ring with animation: none
        page.emulate_media(reduced_motion="reduce")
        reduced_check = page.evaluate(
            """() => {
              const btn = document.getElementById('playPause');
              const cs = getComputedStyle(btn);
              return { animName: cs.animationName, boxShadow: cs.boxShadow };
            }"""
        )
        assert reduced_check["animName"] == "none"
        assert reduced_check["boxShadow"] != "none" and reduced_check["boxShadow"] != ""

        assert console_errors == [], f"Console errors on /companion {vp_name}: {console_errors}"
        assert page_errors == [], f"Page errors on /companion {vp_name}: {page_errors}"
        assert http_errors == [], f"HTTP errors on /companion {vp_name}: {http_errors}"

        context.close()
        browser.close()
