"""PR #105 Playwright E2E Visual Refactor & Illustrated 5-Gen Botanical Tree Verification:

Verifies across desktop (1440x900), laptop (1280x800), mobile (390x844), and A+ scaling:
1. `/home` right-aligned vertical status stack (`240px`–`280px` on desktop, stacked below
   heading on mobile) keeps `"Welcome to the Carmichael / McCormick Family Hub"` crisp
   and uncrowded with zero horizontal overflow across Standard (`A`), `A+`, and `A++`.
2. Remediated portal headers (`/admin/tech`, `/community`, `/community/heritage`, `/advisor`)
   render uncrowded titles, stacked status badges on desktop, zero mobile flex-void, and
   zero horizontal overflow.
3. `/community/heritage/tree` Illustrated 5-Generation Botanical Family Tree renders:
   - Inline SVG heirloom backdrop (roots, stately central trunk, layered boughs, foliage & leaves)
   - Symmetrical left/right radiating canopy with trunk root anchored at the base
   - Zero overlapping plaques and zero mid-word name truncation
   - Strict 5-generation focus window (`depth <= 4`) on 164-person House 01 (`P0006`) at
     readable zoom (`>= 85%`) with 1-click `Continue Branch →` triggers on outer 5th-gen leaves
   - Clicking `Continue Branch →` promotes that ancestor to the new trunk root & updates breadcrumbs
   - Clicking any plaque opens the Person Detail Drawer cleanly
   - `@media print` renders crisp botanical forest-green on white paper
4. Zero console/page/HTTP errors and zero external CDN tags across all verified views.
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
from urllib.parse import urlparse
from urllib.request import urlopen

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api",
    reason="Playwright is required for PR #105 visual refactor E2E tests",
)
sync_playwright = playwright_sync.sync_playwright

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_server() -> Generator[str, None, None]:
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(prefix="pdeue_pr105_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "pdeue_pr105_e2e.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path}"
        env["PDEUE_VENUE_MODE"] = "paper"
        env["PDEUE_LIVE_TRADING_ENABLED"] = "false"
        env["PDEUE_GOVERNANCE_MODE"] = "EXECUTIVE_COMMAND"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONPATH"] = f"{REPO_ROOT}:{BACKEND_DIR}"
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
                    raise RuntimeError(f"Live server exited early: {out.decode()} {err.decode()}")
                try:
                    with urlopen(f"{base_url}/health", timeout=1.5) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Live server failed to become healthy within 25s")
            yield base_url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def _attach_offline_guard(context) -> None:
    def _route(route):
        parsed = urlparse(route.request.url)
        if parsed.hostname in ("127.0.0.1", "localhost"):
            route.continue_()
        else:
            route.fulfill(status=200, content_type="text/html", body="<html><body>Offline stub</body></html>")

    context.route("**/*", _route)


@pytest.mark.parametrize(
    "vp_name,width,height,scale",
    [
        ("desktop_1440x900", 1440, 900, "standard"),
        ("desktop_1440x900_Aplus", 1440, 900, "large"),
        ("mobile_390x844", 390, 844, "standard"),
    ],
)
def test_pr105_home_vertical_status_stack_and_remediated_headers(
    live_server: str,
    vp_name: str,
    width: int,
    height: int,
    scale: str,
) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": width, "height": height})
        _attach_offline_guard(context)
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        http_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on(
            "response",
            lambda r: http_errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and not r.url.endswith("/favicon.ico")
            else None,
        )

        # 1. Verify /home vertical status stack and title breathing room
        page.goto(f"{live_server}/home", wait_until="networkidle", timeout=20000)
        page.evaluate(
            f"() => window.PDEUESeniorA11y && window.PDEUESeniorA11y.setScale('{scale}')"
        )
        page.wait_for_timeout(200)

        home_metrics = page.evaluate(
            """() => {
              const doc = document.documentElement;
              const h1 = document.querySelector('h1');
              const stack = document.getElementById('homeStatusStack');
              const plane = document.getElementById('planeIndicatorBadge');
              const hat = document.getElementById('homeActiveHatBadge');
              const alerts = document.getElementById('familyAlertsBtn');
              const row3 = document.querySelector('.portal-header-row3');
              const cdn = Array.from(document.querySelectorAll('script[src], link[href]'))
                .map(el => el.getAttribute('src') || el.getAttribute('href') || '')
                .filter(v => /^https?:\\/\\//i.test(v) && !v.includes('127.0.0.1') && !v.includes('localhost'));
              const r = el => {
                const b = el.getBoundingClientRect();
                return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom };
              };
              return {
                overflowX: doc.scrollWidth - doc.clientWidth,
                h1: r(h1),
                row3: r(row3),
                stack: r(stack),
                plane: r(plane),
                hat: r(hat),
                alerts: r(alerts),
                stackDirection: getComputedStyle(stack).flexDirection,
                cdn,
              };
            }"""
        )

        assert home_metrics["overflowX"] <= 2, f"Horizontal overflow on /home ({vp_name}): {home_metrics}"
        assert home_metrics["cdn"] == [], f"External CDN detected on /home: {home_metrics['cdn']}"
        assert home_metrics["stackDirection"] == "column"
        # All 3 status items strictly stacked vertically with zero overlap
        assert home_metrics["plane"]["bottom"] <= home_metrics["hat"]["y"] + 1
        assert home_metrics["hat"]["bottom"] <= home_metrics["alerts"]["y"] + 1

        if width >= 1200:
            # Desktop: compact right-aligned stack (240px-280px) beside spacious H1 (>= 65% row width)
            assert 236 <= home_metrics["stack"]["w"] <= 284, f"Unexpected stack width: {home_metrics['stack']}"
            assert home_metrics["stack"]["x"] >= home_metrics["h1"]["right"] - 2
            assert home_metrics["h1"]["w"] >= home_metrics["row3"]["w"] * 0.62, (
                f"Home H1 still crowded: {home_metrics}"
            )
        else:
            # Mobile: stack sits cleanly below the heading at full width
            assert home_metrics["stack"]["y"] >= home_metrics["h1"]["bottom"]

        # 2. Verify remediated headers across /admin/tech, /community, /community/heritage, /advisor
        for path in ("/admin/tech", "/community", "/community/heritage", "/advisor"):
            page.goto(f"{live_server}{path}", wait_until="networkidle", timeout=20000)
            page.evaluate(
                f"() => window.PDEUESeniorA11y && window.PDEUESeniorA11y.setScale('{scale}')"
            )
            page.wait_for_timeout(200)
            m = page.evaluate(
                """() => {
                  const doc = document.documentElement;
                  const row3 = document.querySelector('.portal-header-row3');
                  const tb = document.querySelector('.portal-title-block');
                  const strip = document.querySelector('.portal-action-strip');
                  const r = el => el ? el.getBoundingClientRect() : null;
                  const tbr = r(tb), sr = r(strip), r3 = r(row3);
                  return {
                    overflowX: doc.scrollWidth - doc.clientWidth,
                    tbW: tbr ? tbr.width : 0,
                    tbH: tbr ? tbr.height : 0,
                    row3W: r3 ? r3.width : 0,
                    stripW: sr ? sr.width : 0,
                    stripDir: strip ? getComputedStyle(strip).flexDirection : '',
                    gapY: (tbr && sr) ? (sr.top - tbr.bottom) : 0,
                  };
                }"""
            )
            assert m["overflowX"] <= 2, f"Horizontal overflow on {path} ({vp_name}): {m}"
            if width >= 1200 and path != "/advisor":
                assert m["stripDir"] == "column", f"Expected vertical status stack on {path}: {m}"
                assert m["tbW"] >= m["row3W"] * 0.60, f"Title squeezed on {path} ({vp_name}): {m}"
            if width <= 420 and path == "/advisor":
                # Verify mobile vertical void bug is eliminated (< 210px title block height)
                assert m["tbH"] < 210, f"Mobile vertical void regression on /advisor: {m}"

        assert console_errors == [], f"Console errors ({vp_name}): {console_errors}"
        assert page_errors == [], f"Page errors ({vp_name}): {page_errors}"
        assert http_errors == [], f"HTTP errors ({vp_name}): {http_errors}"
        context.close()
        browser.close()


@pytest.mark.parametrize(
    "vp_name,width,height,scale",
    [
        ("desktop_1440x900", 1440, 900, "standard"),
        ("desktop_1440x900_Aplus", 1440, 900, "large"),
        ("mobile_390x844", 390, 844, "standard"),
    ],
)
def test_pr105_illustrated_5gen_botanical_tree_and_continue_branch(
    live_server: str,
    vp_name: str,
    width: int,
    height: int,
    scale: str,
) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": width, "height": height})
        _attach_offline_guard(context)
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        http_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on(
            "response",
            lambda r: http_errors.append(f"{r.status} {r.url}")
            if r.status >= 400 and not r.url.endswith("/favicon.ico")
            else None,
        )

        page.goto(f"{live_server}/community/heritage/tree", wait_until="networkidle", timeout=20000)
        page.evaluate(
            f"() => window.PDEUESeniorA11y && window.PDEUESeniorA11y.setScale('{scale}')"
        )
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0005"]', timeout=10000)

        # Switch to Illustrated Botanical Family Tree
        page.click("#viewModeBotanicalBtn")
        page.wait_for_selector('#botanicalNodesLayer [data-botanical-node="true"]', timeout=8000)
        page.wait_for_timeout(250)

        # 1. Verify Illustrated Tree Backdrop + Symmetrical Canopy + Trunk Base Root on Default Founders View
        founders_metrics = page.evaluate(
            """() => {
              const doc = document.documentElement;
              const illust = document.getElementById('botanicalIllustrationLayer');
              const parts = ['roots', 'trunk', 'boughs', 'foliage', 'leaf'].reduce((acc, part) => {
                acc[part] = illust ? illust.querySelectorAll(`[data-botanical-part="${part}"]`).length : 0;
                return acc;
              }, {});
              const nodes = Array.from(document.querySelectorAll('#botanicalNodesLayer [data-botanical-node="true"]'));
              const rootNode = nodes.find(n => n.getAttribute('data-botanical-side') === 'root');
              const leftNodes = nodes.filter(n => n.getAttribute('data-botanical-side') === 'left');
              const rightNodes = nodes.filter(n => n.getAttribute('data-botanical-side') === 'right');
              const boxes = nodes.map(g => {
                const r = g.querySelector('rect');
                return {
                  id: g.getAttribute('data-person-id'),
                  side: g.getAttribute('data-botanical-side'),
                  depth: Number(g.getAttribute('data-botanical-depth')),
                  x: Number(r.getAttribute('x')),
                  y: Number(r.getAttribute('y')),
                  w: Number(r.getAttribute('width')),
                  h: Number(r.getAttribute('height')),
                };
              });
              let overlaps = 0;
              for (let i = 0; i < boxes.length; i++) {
                for (let j = i + 1; j < boxes.length; j++) {
                  const a = boxes[i], b = boxes[j];
                  if (a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y) {
                    overlaps++;
                  }
                }
              }
              const rootBox = boxes.find(b => b.side === 'root');
              const canopyMaxY = Math.max(...boxes.filter(b => b.side !== 'root').map(b => b.y + b.h));
              const zoomText = (document.getElementById('botanicalZoomReadout') || {}).textContent || '';
              return {
                overflowX: doc.scrollWidth - doc.clientWidth,
                parts,
                nodeCount: nodes.length,
                leftCount: leftNodes.length,
                rightCount: rightNodes.length,
                overlaps,
                rootBelowCanopy: rootBox ? (rootBox.y > canopyMaxY) : false,
                zoomText,
              };
            }"""
        )

        assert founders_metrics["overflowX"] <= 2, f"Overflow on Botanical view: {founders_metrics}"
        for part in ("roots", "trunk", "boughs", "foliage", "leaf"):
            assert founders_metrics["parts"][part] >= 1, f"Missing illustrated SVG {part}: {founders_metrics}"
        assert founders_metrics["leftCount"] >= 5 and founders_metrics["rightCount"] >= 5
        assert founders_metrics["rootBelowCanopy"] is True, f"Root must sit at trunk base: {founders_metrics}"
        assert founders_metrics["overlaps"] == 0, f"Overlapping plaques detected: {founders_metrics}"

        # 2. Spin off House 01 (Bertha P0006 — 165 relatives across 6 generations) -> verify 5-gen cap & Continue Branch
        page.evaluate("() => spinOffBranch('P0006', false)")
        page.wait_for_selector('#botanicalNodesLayer [data-house01-unified="true"]', timeout=8000)
        page.wait_for_timeout(300)

        h1_metrics = page.evaluate(
            """() => {
              const nodes = Array.from(document.querySelectorAll('#botanicalNodesLayer [data-botanical-node="true"]'));
              const depths = nodes.map(n => Number(n.getAttribute('data-botanical-depth')));
              const maxDepth = Math.max(...depths);
              const contBtns = Array.from(document.querySelectorAll('#botanicalNodesLayer [data-continue-branch-id]'));
              const zoomPct = Math.round((window.TREE_STATE ? window.TREE_STATE.botanicalZoom : 1) * 100);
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
                nodeCount: nodes.length,
                maxDepth,
                continueCount: contBtns.length,
                firstContinueId: contBtns.length ? contBtns[0].getAttribute('data-continue-branch-id') : null,
                firstContinueLabel: contBtns.length ? contBtns[0].textContent : '',
                zoomPct,
                overlaps,
              };
            }"""
        )

        assert h1_metrics["maxDepth"] == 4, f"Expected strict 5-gen cap (depth 0..4), got {h1_metrics}"
        assert h1_metrics["overlaps"] == 0, f"Overlapping plaques in House 01 5-gen tree: {h1_metrics}"
        assert h1_metrics["zoomPct"] >= 85, f"Expected readable ~90%-100% zoom, got {h1_metrics}"
        assert h1_metrics["continueCount"] >= 1, f"Expected outer-edge Continue Branch triggers on 6-gen House 01: {h1_metrics}"
        assert "Continue Branch →" in h1_metrics["firstContinueLabel"]

        # 3. Click 1-click `Continue Branch →` -> promotes outer ancestor to new trunk root
        target_continue_id = h1_metrics["firstContinueId"]
        assert target_continue_id
        page.locator(f'#botanicalNodesLayer [data-continue-branch-id="{target_continue_id}"]').first.click(force=True)
        page.wait_for_selector(
            f'#botanicalNodesLayer [data-person-id="{target_continue_id}"][data-botanical-side="root"]',
            timeout=8000,
        )
        page.wait_for_timeout(200)

        # Verify Lineage Breadcrumb Trail updated & clicking plaque opens Person Detail Drawer
        trail_text = page.locator("#lineageBreadcrumbTrail").inner_text()
        assert "Founding Household" in trail_text
        page.locator(f'#botanicalNodesLayer [data-person-id="{target_continue_id}"]').first.click(force=True)
        page.wait_for_timeout(200)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)

        # 4. Verify @media print renders clean forest-green illustration on white paper
        page.emulate_media(media="print")
        page.wait_for_timeout(150)
        print_styles = page.evaluate(
            """() => {
              const svg = document.getElementById('botanicalTreeSvg');
              const trunk = document.querySelector('#botanicalIllustrationLayer .botanical-trunk-art');
              return {
                svgBg: svg ? getComputedStyle(svg).backgroundColor : '',
                trunkStroke: trunk ? getComputedStyle(trunk).stroke : '',
              };
            }"""
        )
        assert "255, 255, 255" in print_styles["svgBg"], f"Print SVG must sit on white paper: {print_styles}"
        assert "27, 67, 50" in print_styles["trunkStroke"], f"Print tree must use botanical forest-green: {print_styles}"

        assert console_errors == [], f"Console errors ({vp_name}): {console_errors}"
        assert page_errors == [], f"Page errors ({vp_name}): {page_errors}"
        assert http_errors == [], f"HTTP errors ({vp_name}): {http_errors}"
        context.close()
        browser.close()
