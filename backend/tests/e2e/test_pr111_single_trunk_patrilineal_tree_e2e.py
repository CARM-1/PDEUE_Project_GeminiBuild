"""PR #111 Playwright E2E Verification: Single-Trunk Biblical Patrilineal Family Tree,
Unified Founding & House 01 Carmichael Cards, Affinity Relationship Calculator,
Sibling Views, Print Headers & Intact /companion Transport Cues."""
from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from typing import Any
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr111_single_trunk_tree"

VIEWPORTS = {
    "desktop_1440x900": {"width": 1440, "height": 900},
    "mobile_390x844": {"width": 390, "height": 844},
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_get(url: str, timeout: float = 2.0) -> int:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return int(resp.status)


@pytest.fixture(scope="module")
def live_server() -> Any:
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pdeue_pr111_e2e_") as tmpdir:
        db_path = pathlib.Path(tmpdir) / "pr111_e2e.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path}"
        env["PDEUE_ALLOW_SEED"] = "1"
        env["PDEUE_VENUE_MODE"] = "paper"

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

        deadline = time.monotonic() + 20.0
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                err_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
                raise RuntimeError(f"uvicorn exited prematurely ({proc.returncode}): {err_out}")
            try:
                if _http_get(f"{base_url}/health", timeout=1.0) == 200:
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(0.2)

        if not ready:
            proc.terminate()
            raise RuntimeError("Live FastAPI server did not become ready in time")

        try:
            yield base_url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr111_single_trunk_patrilineal_tree_all_views_and_calculator_e2e(
    live_server: str,
    vp_name: str,
    vp_size: dict[str, int],
) -> None:
    base_host = urlparse(live_server).netloc
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []
    external_cdns: list[str] = []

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

        def _guard_external(route: Any) -> None:
            url = route.request.url
            parsed = urlparse(url)
            if parsed.scheme in {"http", "https"} and parsed.netloc != base_host:
                external_cdns.append(url)
                route.abort()
            else:
                route.continue_()

        page.route("**/*", _guard_external)

        page.goto(f"{live_server}/community/heritage/tree", wait_until="networkidle", timeout=20000)
        page.wait_for_selector('#familyTreeSvg [data-founding-household="true"]', timeout=10000)
        page.wait_for_selector('#familyTreeSvg [data-house01-unified="true"]', timeout=10000)
        page.wait_for_selector("#calcPrimaryLabel", timeout=10000)
        page.wait_for_timeout(200)

        # 1. Classic Single-Trunk Patrilineal Tree Verification
        classic = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const foundingCards = svg.querySelectorAll('[data-founding-household="true"]');
              const separateOlaCard = svg.querySelector('#treeNodesLayer > [data-person-id="P0004"]');
              const separateBerthaCard = svg.querySelector('#treeNodesLayer > [data-person-id="P0006"]');
              const singleTrunk = svg.querySelectorAll('[data-single-trunk-line="true"]');
              const house01Cards = svg.querySelectorAll('[data-house01-unified="true"]');
              const totalNodes = svg.querySelectorAll('#treeNodesLayer > [data-person-id]').length;
              const fCard = foundingCards[0];
              const h01Card = house01Cards[0];
              const doc = document.documentElement;
              const cdnTags = Array.from(document.querySelectorAll('script[src], link[href]'))
                .map(el => el.getAttribute('src') || el.getAttribute('href') || '')
                .filter(u => /^https?:\\/\\//i.test(u));
              return {
                overflowX: doc.scrollWidth - window.innerWidth,
                cdnTags,
                foundingCount: foundingCards.length,
                hasSeparateOlaCard: Boolean(separateOlaCard),
                hasSeparateBerthaCard: Boolean(separateBerthaCard),
                singleTrunkCount: singleTrunk.length,
                house01Count: house01Cards.length,
                totalNodes,
                foundingText: fCard ? fCard.textContent : '',
                house01Text: h01Card ? h01Card.textContent : '',
                house01PersonId: h01Card ? h01Card.getAttribute('data-person-id') : '',
                breadcrumbText: (document.getElementById('lineageBreadcrumbTrail') || {}).textContent || '',
                printTitle: (document.getElementById('printSheetTitle') || {}).textContent || '',
              };
            }"""
        )

        assert classic["overflowX"] <= 2, f"Overflow on {vp_name}: {classic['overflowX']}"
        assert classic["cdnTags"] == []
        assert classic["foundingCount"] == 1, f"Expected strictly 1 Founding Household root card: {classic}"
        assert classic["hasSeparateOlaCard"] is False, "Dual side-by-side founder box must be eliminated"
        assert classic["singleTrunkCount"] == 1, "Expected 1 single vertical trunk line dropping from root card"
        assert classic["house01Count"] == 1, "Expected strictly 1 unified House 01 Carmichael card"
        assert classic["hasSeparateBerthaCard"] is False, "Side-by-side House 01 Bertha box must be eliminated"
        assert classic["totalNodes"] == 13, f"Expected 1 Founding + 12 unified Houses = 13 nodes, got {classic['totalNodes']}"
        assert "FOUNDING HOUSEHOLD" in classic["foundingText"]
        assert "William Fletcher McCormick" in classic["foundingText"]
        assert "Founding Patriarch · Primary Paternal Root" in classic["foundingText"]
        assert 'm. Mary Viola "Ola" McCormick — Founding Matriarch' in classic["foundingText"]
        assert "Maternal Bridge: Roderick & Dillie Gaddy ↗" in classic["foundingText"]
        assert classic["house01PersonId"] == "P0920"
        assert "HOUSE 01 · CARMICHAEL CLAN" in classic["house01Text"]
        assert 'William F. "Willie" Carmichael' in classic["house01Text"]
        assert "Secondary Founder · Carmichael Clan" in classic["house01Text"]
        assert 'via Bertha "Bert" McCormick (1895–1943)' in classic["house01Text"]
        assert 'Founding Patriarch: William Fletcher McCormick (m. Mary Viola "Ola" McCormick)' in classic["breadcrumbText"]
        assert 'Founding Patriarch: William Fletcher McCormick (m. Mary Viola "Ola" McCormick)' in classic["printTitle"]

        page.locator("#treeViewport").scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr111_classic_single_trunk_{vp_name}.png"), full_page=False)

        # 2. Independently clickable inline spouse/bridge links open their respective Person Detail Drawers
        page.locator('#familyTreeSvg [data-inline-spouse-id="P0004"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        assert 'Mary Viola "Ola" McCormick' in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        page.locator('#familyTreeSvg [data-inline-spouse-id="P0006"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        assert 'Bertha "Bert" McCormick' in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        page.locator('#familyTreeSvg [data-inline-spouse-id="P0184"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        assert "Tessie Portia McQueen" in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        # 3. Subordinated Maternal Bridge pill focuses single-trunk Roderick McCormick (P0001) + clickable Dillie (P0002)
        page.locator('#familyTreeSvg [data-maternal-bridge-btn="true"]').click(force=True)
        page.wait_for_selector('#familyTreeSvg [data-extended-root="true"][data-person-id="P0001"]', timeout=8000)
        page.wait_for_timeout(200)
        ext_info = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const extRoot = svg.querySelector('[data-extended-root="true"]');
              const sepDillie = svg.querySelector('#treeNodesLayer > [data-person-id="P0002"]');
              const childOne = svg.querySelector('[data-child-one-bridge="true"]');
              const extTrunk = svg.querySelectorAll('[data-extended-trunk-line="true"]').length;
              return {
                rootText: extRoot ? extRoot.textContent : '',
                hasSeparateDillie: Boolean(sepDillie),
                hasChildOneBridge: Boolean(childOne),
                extTrunk,
              };
            }"""
        )
        assert "Roderick McCormick" in ext_info["rootText"]
        assert 'm. Dillie "Gaddy" McCormick' in ext_info["rootText"]
        assert ext_info["hasSeparateDillie"] is False
        assert ext_info["hasChildOneBridge"] is True
        assert ext_info["extTrunk"] == 1

        # Clicking inline m. Dillie opens P0002 Person Detail Drawer
        page.locator('#familyTreeSvg [data-inline-spouse-id="P0002"]').click(force=True)
        page.wait_for_timeout(180)
        assert "Dillie" in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        # Turn off reference toggle for clean Botanical / House 01 check
        page.uncheck("#toggleReferenceBranches")
        page.wait_for_timeout(250)

        # 4. House 01 Spin-Off: Breadcrumb & Print Title verification
        page.evaluate("() => spinOffBranch('P0920', false)")
        page.wait_for_selector("#resetSubtreeRootBtn", state="visible", timeout=8000)
        page.wait_for_timeout(200)
        h01_spin = page.evaluate(
            """() => ({
              crumb: (document.getElementById('lineageBreadcrumbTrail') || {}).textContent || '',
              printTitle: (document.getElementById('printSheetTitle') || {}).textContent || '',
            })"""
        )
        assert "Founding Household" in h01_spin["crumb"]
        assert "House 01 · Carmichael Clan" in h01_spin["crumb"]
        assert (
            'House 01 · Carmichael Clan — Secondary Founder: William F. "Willie" Carmichael (via Bertha "Bert" McCormick)'
            == h01_spin["printTitle"]
        )
        page.click("#resetSubtreeRootBtn")
        page.wait_for_timeout(250)

        # 5. Botanical Lineage Tree: Single Founding Household plaque + Unified House 01 plaque + zero overlaps
        page.click("#viewModeBotanicalBtn")
        page.wait_for_selector('#botanicalNodesLayer [data-founding-household="true"]', timeout=8000)
        page.wait_for_timeout(200)
        bot = page.evaluate(
            """() => {
              const root = document.querySelector('#botanicalNodesLayer [data-founding-household="true"]');
              const h01 = document.querySelector('#botanicalNodesLayer [data-house01-unified="true"]');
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
                rootText: root ? root.textContent : '',
                h01Text: h01 ? h01.textContent : '',
                overlaps,
              };
            }"""
        )
        assert "FOUNDING HOUSEHOLD" in bot["rootText"]
        assert "William Fletcher McCormick" in bot["rootText"]
        assert 'm. Mary Viola "Ola" McCormick — Founding Matriarch' in bot["rootText"]
        assert "HOUSE 01 · CARMICHAEL CLAN" in bot["h01Text"]
        assert 'William F. "Willie" Carmichael' in bot["h01Text"]
        assert 'via Bertha "Bert" McCormick (1895–1943)' in bot["h01Text"]
        assert bot["overlaps"] == 0

        if vp_name == "desktop_1440x900":
            page.locator("#botanicalViewport").scroll_into_view_if_needed()
            page.wait_for_timeout(120)
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr111_botanical_unified_{vp_name}.png"), full_page=False)

        # 6. Easy-Read Directory: Single Founding Household banner + House 01 Willie via Bertha + clickable inline m. Spouse
        page.click("#viewModeDirectoryBtn")
        page.wait_for_selector('#familyDirectoryContent [data-dir-founding-banner="true"]', timeout=8000)
        dir_info = page.evaluate(
            """() => {
              const banner = document.querySelector('#familyDirectoryContent [data-dir-founding-banner="true"]');
              const h01 = document.querySelector('#familyDirectoryContent [data-dir-house="HOUSE-01"]');
              const h01Unified = h01 ? h01.querySelector('[data-house01-unified="true"]') : null;
              return {
                bannerFoundingCards: banner ? banner.querySelectorAll('[data-founding-household="true"]').length : 0,
                bannerText: banner ? banner.textContent : '',
                h01Text: h01Unified ? h01Unified.textContent : '',
              };
            }"""
        )
        assert dir_info["bannerFoundingCards"] == 1
        assert "Founding Household" in dir_info["bannerText"]
        assert "William Fletcher McCormick" in dir_info["bannerText"]
        assert 'William F. "Willie" Carmichael' in dir_info["h01Text"]
        assert 'via Bertha "Bert" McCormick' in dir_info["h01Text"]

        page.locator('#familyDirectoryContent [data-dir-house="HOUSE-01"] [data-inline-spouse-id="P0006"]').click()
        page.wait_for_timeout(180)
        assert 'Bertha "Bert" McCormick' in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        # 7. Structured Family Table: Default priority sort + Bloodline & Founders Only filter toggle
        page.click("#viewModeTableBtn")
        page.wait_for_selector("#familyTableBody tr[data-table-row-id]", timeout=8000)
        all_rows = page.locator("#familyTableBody tr[data-table-row-id]").count()
        first_row_id = page.locator("#familyTableBody tr[data-table-row-id]").first.get_attribute("data-table-row-id")
        assert first_row_id == "P0005", f"Expected default priority sort to lead with P0005, got {first_row_id}"
        assert all_rows >= 650

        page.click("#tableFilterBloodlineBtn")
        page.wait_for_timeout(150)
        blood_rows = page.locator("#familyTableBody tr[data-table-row-id]").count()
        assert 0 < blood_rows < all_rows, f"Bloodline filter should exclude non-founder married-in spouses: {blood_rows} vs {all_rows}"
        assert page.locator('#familyTableBody tr[data-table-row-id="P0920"]').count() == 1
        assert page.locator('#familyTableBody tr[data-table-row-id="P0005"]').count() == 1
        assert page.locator('#familyTableBody tr[data-table-row-id="P0184"]').count() == 0

        page.click("#tableFilterAllBtn")
        page.wait_for_timeout(150)
        assert page.locator("#familyTableBody tr[data-table-row-id]").count() == all_rows

        # 8. Relationship Calculator Guardrails: Picker household context, P0920 affinity & Maternal Bridge trail
        page.fill("#calcPickerA", "Tessie Portia McQueen")
        page.wait_for_selector('#calcSuggestionsA [data-picker-person-id="P0184"]', timeout=5000)
        tessie_opt = page.locator('#calcSuggestionsA [data-picker-person-id="P0184"]').inner_text()
        assert 'm. Arvell "Son" McCormick' in tessie_opt
        assert "House 02" in tessie_opt
        page.click('#calcSuggestionsA [data-picker-person-id="P0184"]')
        page.wait_for_timeout(100)

        # P0920 <-> P0007 spousal affinity
        page.select_option("#calcPersonA", "P0920", force=True)
        page.select_option("#calcPersonB", "P0007", force=True)
        page.click("#calcRelationshipBtn")
        page.wait_for_function(
            "() => (document.getElementById('calcPrimaryLabel')?.textContent || '').includes('Brother-in-Law')",
            timeout=6000,
        )
        affinity_txt = page.locator("#calcResultCard").inner_text()
        assert "Secondary Founder of the Carmichael Clan" in affinity_txt
        assert 'Bertha "Bert" McCormick' in affinity_txt
        assert "brother-in-law" in affinity_txt.lower()

        if vp_name == "desktop_1440x900":
            page.locator("#relationshipCalculatorPanel").scroll_into_view_if_needed()
            page.wait_for_timeout(120)
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr111_calc_affinity_{vp_name}.png"), full_page=False)

        # Cross-branch P0018 <-> P0706 labels P0004 as Maternal Bloodline Bridge
        page.select_option("#calcPersonA", "P0018", force=True)
        page.select_option("#calcPersonB", "P0706", force=True)
        page.click("#calcRelationshipBtn")
        page.wait_for_function(
            "() => (document.getElementById('calcLineageTrails')?.textContent || '').includes('Maternal Bloodline Bridge')",
            timeout=6000,
        )
        trail_txt = page.locator("#calcLineageTrails").inner_text()
        assert 'Mary Viola "Ola" McCormick (Maternal Bloodline Bridge)' in trail_txt
        assert "William Fletcher McCormick" not in trail_txt

        # 9. Verify /companion flashing green Play -> amber-gold Pause cues remain intact
        page.goto(f"{live_server}/companion", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("#playPause", timeout=10000)
        comp_state = page.evaluate(
            """() => {
              const btn = document.getElementById('playPause');
              const sel = document.getElementById('voiceSelect');
              return {
                hasPlayPulse: btn ? btn.classList.contains('transport-pulse-play') : false,
                voiceVal: sel ? sel.value : '',
              };
            }"""
        )
        assert comp_state["hasPlayPulse"] is True
        assert comp_state["voiceVal"] == "studio:mentor_m_aa"

        assert console_errors == [], f"Console errors on {vp_name}: {console_errors}"
        assert page_errors == [], f"Page errors on {vp_name}: {page_errors}"
        assert http_errors == [], f"HTTP errors on {vp_name}: {http_errors}"
        assert external_cdns == [], f"External CDN requests on {vp_name}: {external_cdns}"

        context.close()
        browser.close()
