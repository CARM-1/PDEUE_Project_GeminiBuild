"""PR #112 Playwright E2E Verification: Zero-Crossing Reingold-Tilford Tidy-Tree Classic Diagram,
90-Degree Orthogonal Bus Connectors, Branch-by-Branch Expand/Collapse, Gold Lineage Track Highlight,
Wrapped Multi-Spouse Pills, and Intact PR #111 / PR #110 Views."""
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
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr112_tidy_tree"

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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr112_e2e_") as tmpdir:
        db_path = pathlib.Path(tmpdir) / "pr112_e2e.db"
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


GEOMETRY_AUDIT_JS = """() => {
  const svg = document.getElementById('familyTreeSvg');
  const nodes = Array.from(svg.querySelectorAll('#treeNodesLayer > g'));
  const cards = nodes.map(g => {
    const r = g.querySelector('rect');
    return {
      cardId: g.getAttribute('data-card-id') || g.getAttribute('data-person-id') || '',
      personId: g.getAttribute('data-person-id') || '',
      x: Number(r.getAttribute('x')),
      y: Number(r.getAttribute('y')),
      w: Number(r.getAttribute('width')),
      h: Number(r.getAttribute('height')),
    };
  });

  // 1. Pairwise card overlap check
  const cardOverlaps = [];
  for (let i = 0; i < cards.length; i++) {
    for (let j = i + 1; j < cards.length; j++) {
      const a = cards[i], b = cards[j];
      if (a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y) {
        cardOverlaps.push([a.cardId, b.cardId]);
      }
    }
  }

  // 2. Connector orthogonality & zero cross-branch intersection check
  const segEls = Array.from(svg.querySelectorAll('#treeEdgesLayer path[data-connector-parent]'));
  const nonOrthogonal = [];
  const segs = segEls.map(el => {
    const d = (el.getAttribute('d') || '').trim();
    const x1 = Number(el.getAttribute('data-x1'));
    const y1 = Number(el.getAttribute('data-y1'));
    const x2 = Number(el.getAttribute('data-x2'));
    const y2 = Number(el.getAttribute('data-y2'));
    const parent = el.getAttribute('data-connector-parent') || '';
    const child = el.getAttribute('data-connector-child') || '';
    const kind = el.getAttribute('data-connector-segment') || '';
    const isVert = Math.abs(x1 - x2) < 0.5 && Math.abs(y1 - y2) > 0.5;
    const isHoriz = Math.abs(y1 - y2) < 0.5 && Math.abs(x1 - x2) > 0.5;
    const hasCurve = /[CQAST]/i.test(d);
    if ((!isVert && !isHoriz) || hasCurve) {
      nonOrthogonal.push({ parent, child, kind, d });
    }
    return {
      parent,
      child,
      kind,
      isVert,
      isHoriz,
      minX: Math.min(x1, x2),
      maxX: Math.max(x1, x2),
      minY: Math.min(y1, y2),
      maxY: Math.max(y1, y2),
    };
  });

  const crossings = [];
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      const a = segs[i], b = segs[j];
      // Different branches must NEVER intersect
      if (a.parent === b.parent) continue;
      let hit = false;
      if (a.isHoriz && b.isVert) {
        hit = (b.minX >= a.minX && b.minX <= a.maxX && a.minY >= b.minY && a.minY <= b.maxY);
      } else if (a.isVert && b.isHoriz) {
        hit = (a.minX >= b.minX && a.minX <= b.maxX && b.minY >= a.minY && b.minY <= a.maxY);
      } else if (a.isHoriz && b.isHoriz) {
        hit = (Math.abs(a.minY - b.minY) < 0.5 && a.minX <= b.maxX && a.maxX >= b.minX);
      } else if (a.isVert && b.isVert) {
        hit = (Math.abs(a.minX - b.minX) < 0.5 && a.minY <= b.maxY && a.maxY >= b.minY);
      }
      if (hit) {
        crossings.push({ a: a.parent + ':' + a.kind, b: b.parent + ':' + b.kind });
      }
    }
  }

  return {
    cardCount: cards.length,
    segmentCount: segs.length,
    cardOverlaps,
    nonOrthogonal,
    crossings,
    cards,
  };
}"""


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr112_tidy_tree_orthogonal_connectors_expand_highlight_and_pills_e2e(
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

        # 1. Default Full 12-House Tidy-Tree: 1 Founding Household centered above 12 Houses in ONE uncrossed row
        page.goto(f"{live_server}/community/heritage/tree", wait_until="networkidle", timeout=20000)
        page.wait_for_selector('#familyTreeSvg [data-founding-household="true"]', timeout=10000)
        page.wait_for_selector('#familyTreeSvg [data-house01-unified="true"]', timeout=10000)
        page.wait_for_timeout(200)

        full_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert full_geom["cardCount"] == 13, f"Expected 1 Founding + 12 Houses = 13 nodes, got {full_geom['cardCount']}"
        assert full_geom["cardOverlaps"] == [], f"Overlapping cards on default Full Tree: {full_geom['cardOverlaps']}"
        assert full_geom["nonOrthogonal"] == [], f"Non-orthogonal connectors on Full Tree: {full_geom['nonOrthogonal']}"
        assert full_geom["crossings"] == [], f"Crossing connectors on Full Tree: {full_geom['crossings']}"

        # All 12 House root cards must share ONE single horizontal row (eliminating wrapped 4x3 grid)
        house_cards = [c for c in full_geom["cards"] if c["personId"] != "P0005"]
        assert len(house_cards) == 12
        house_ys = {round(c["y"]) for c in house_cards}
        assert len(house_ys) == 1, f"All 12 Houses must sit in 1 uncrossed horizontal row, got Y rows: {house_ys}"
        assert page.locator('#familyTreeSvg [data-single-trunk-line="true"]').count() == 1
        assert page.locator('#familyTreeSvg [data-connector-segment="crossbar"]').count() == 1

        if vp_name == "desktop_1440x900":
            page.locator("#treeViewport").scroll_into_view_if_needed()
            page.wait_for_timeout(120)
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr112_full_tidy_tree_{vp_name}.png"), full_page=False)

        # 2. Spin off House 01 (165 relatives) -> opens Studio cleanly at default depth (root + 7 immediate Gen-2 children)
        page.evaluate("() => spinOffBranch('P0920', true)")
        page.wait_for_selector("#treeStudioModal.open", timeout=8000)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0018"]', timeout=8000)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0143"]', timeout=8000)
        page.wait_for_timeout(250)

        h01_default = page.evaluate(GEOMETRY_AUDIT_JS)
        assert h01_default["cardCount"] == 8, f"Expected House 01 root + 7 Gen-2 children = 8 nodes, got {h01_default['cardCount']}"
        assert h01_default["cardOverlaps"] == [], f"Overlapping cards in House 01 default: {h01_default['cardOverlaps']}"
        assert h01_default["nonOrthogonal"] == [], f"Non-orthogonal connectors in House 01: {h01_default['nonOrthogonal']}"
        assert h01_default["crossings"] == [], f"Crossing connectors in House 01 default: {h01_default['crossings']}"

        # Verify + Expand (N) toggles on Gen-2 parents (e.g. John Willie Carmichael P0018)
        jwc_toggle = page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]')
        assert jwc_toggle.count() == 1
        assert jwc_toggle.get_attribute("data-branch-expanded") == "false"
        assert "+ Expand (4)" in (jwc_toggle.text_content() or "")
        assert page.locator('#familyTreeSvg [data-person-id="P0026"]').count() == 0  # Gen 3 folded until expanded

        # 3. Wrapped Multi-Spouse Pill Bounds Check on David Lee Carmichael (P0143 — 3 spouses: Lila, Lottie Odom Carmichael, Deborah)
        david_pills = page.evaluate(
            """() => {
              const card = document.querySelector('#familyTreeSvg [data-person-id="P0143"]');
              const outer = card.querySelector('rect');
              const cardBox = {
                x: Number(outer.getAttribute('x')),
                y: Number(outer.getAttribute('y')),
                w: Number(outer.getAttribute('width')),
                h: Number(outer.getAttribute('height')),
              };
              const pills = Array.from(card.querySelectorAll('[data-spouse-pill="true"]')).map(g => {
                const r = g.querySelector('rect');
                const t = g.querySelector('text');
                const tb = t.getBBox();
                return {
                  spouseId: g.getAttribute('data-inline-spouse-id'),
                  row: Number(g.getAttribute('data-spouse-pill-row')),
                  text: t.textContent,
                  rx: Number(r.getAttribute('x')),
                  ry: Number(r.getAttribute('y')),
                  rw: Number(r.getAttribute('width')),
                  rh: Number(r.getAttribute('height')),
                  tx: tb.x,
                  tw: tb.width,
                };
              });
              return { cardBox, pills };
            }"""
        )
        assert len(david_pills["pills"]) == 3, f"Expected all 3 spouses for David Lee Carmichael: {david_pills}"
        pill_rows = {pill["row"] for pill in david_pills["pills"]}
        assert len(pill_rows) >= 2, f"Expected 3 spouse pills to wrap across >= 2 rows: {david_pills}"
        cb = david_pills["cardBox"]
        for pill in david_pills["pills"]:
            assert pill["rx"] >= cb["x"] + 6, f"Spouse pill overflows left card border: {pill} vs {cb}"
            assert pill["rx"] + pill["rw"] <= cb["x"] + cb["w"] - 6, f"Spouse pill overflows right card border: {pill} vs {cb}"
            assert pill["ry"] >= cb["y"] and pill["ry"] + pill["rh"] <= cb["y"] + cb["h"], f"Spouse pill overflows vertical card bounds: {pill} vs {cb}"
            assert pill["tx"] + pill["tw"] <= pill["rx"] + pill["rw"] - 2, f"Spouse pill text clips past right pill border: {pill}"

        # Clicking one of David Lee Carmichael's wrapped spouse pills opens that spouse's Person Detail Drawer
        page.locator('#familyTreeSvg [data-person-id="P0143"] [data-inline-spouse-id="P0145"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        assert "Lottie Odom Carmichael" in page.locator("#detailPersonName").inner_text()
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)

        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr112_house01_default_wrapped_pills_{vp_name}.png"), full_page=False)

        # 4. Branch-by-Branch Expand & Collapse on John Willie Carmichael (P0018)
        jwc_toggle.click(force=True)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0026"]', timeout=6000)
        page.wait_for_timeout(180)
        assert page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]').get_attribute("data-branch-expanded") == "true"
        assert "− Collapse" in (page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]').text_content() or "")

        jwc_expanded_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert jwc_expanded_geom["cardCount"] == 12, f"Expected 8 + 4 children of P0018 = 12 nodes, got {jwc_expanded_geom['cardCount']}"
        assert jwc_expanded_geom["cardOverlaps"] == []
        assert jwc_expanded_geom["nonOrthogonal"] == []
        assert jwc_expanded_geom["crossings"] == []

        # Verify P0018 sits centered above his 4 children (P0020, P0026, P0040, P0056)
        cards_by_id = {c["personId"]: c for c in jwc_expanded_geom["cards"]}
        jwc_cx = cards_by_id["P0018"]["x"] + cards_by_id["P0018"]["w"] / 2
        kid_cxs = [cards_by_id[k]["x"] + cards_by_id[k]["w"] / 2 for k in ("P0020", "P0026", "P0040", "P0056")]
        kids_mid_cx = (min(kid_cxs) + max(kid_cxs)) / 2
        assert abs(jwc_cx - kids_mid_cx) <= 2.0, f"P0018 should sit centered directly over his children: {jwc_cx} vs {kids_mid_cx}"

        # 5. Gold Lineage Track Highlight: expand James Willie (P0026) -> hover Ronnie Carmichael (P0028)
        page.locator('#familyTreeSvg [data-branch-toggle-id="P0026"]').click(force=True)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0028"]', timeout=6000)
        page.wait_for_timeout(180)

        # Trigger hover on Ronnie Carmichael (P0028)
        page.evaluate(
            """() => {
              const el = document.querySelector('#familyTreeSvg [data-person-id="P0028"]');
              el.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
            }"""
        )
        page.wait_for_timeout(200)
        hover_state = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const activeCards = Array.from(svg.querySelectorAll('#treeNodesLayer > g.lineage-track-active'))
                .map(el => el.getAttribute('data-person-id')).sort();
              const overlayPaths = Array.from(svg.querySelectorAll('#treeHighlightLayer [data-lineage-track-path="true"]'))
                .map(el => el.getAttribute('data-connector-parent') + '->' + el.getAttribute('data-connector-child'));
              const davidEl = svg.querySelector('#treeNodesLayer > [data-person-id="P0143"]');
              return {
                highlightMode: svg.classList.contains('lineage-highlight-mode'),
                activeCards,
                overlayPaths,
                davidActive: davidEl ? davidEl.classList.contains('lineage-track-active') : null,
                davidOpacity: davidEl ? parseFloat(getComputedStyle(davidEl).opacity) : null,
              };
            }"""
        )
        assert hover_state["highlightMode"] is True
        assert hover_state["activeCards"] == ["P0018", "P0026", "P0028", "P0920"], f"Unexpected ancestor highlight track: {hover_state}"
        assert len(hover_state["overlayPaths"]) == 3, f"Expected 3 gold orthogonal overlay edges on P0920->P0018->P0026->P0028: {hover_state}"
        assert hover_state["davidActive"] is False
        assert hover_state["davidOpacity"] is not None and 0.60 <= hover_state["davidOpacity"] <= 0.72

        if vp_name == "desktop_1440x900":
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr112_gold_lineage_track_{vp_name}.png"), full_page=False)

        # Mouse-leave clears hover highlight cleanly
        page.evaluate(
            """() => {
              const el = document.querySelector('#familyTreeSvg [data-person-id="P0028"]');
              el.dispatchEvent(new MouseEvent('mouseleave', { bubbles: false }));
            }"""
        )
        page.wait_for_timeout(120)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")

        # Pinned highlight via click -> stays active after closing drawer -> clears cleanly on Escape
        page.locator('#familyTreeSvg [data-person-id="P0028"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        # Studio stays open because Escape cleared the pinned highlight first!
        assert page.locator("#treeStudioModal").evaluate("el => el.classList.contains('open')")

        # Collapse P0018 branch back cleanly via − Collapse
        page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator('#familyTreeSvg [data-person-id="P0026"]').count() == 0
        assert page.locator('#familyTreeSvg [data-person-id="P0028"]').count() == 0
        assert page.locator('#familyTreeSvg #treeNodesLayer > g').count() == 8

        # 6. Full House 01 Expand All inside Studio: Geometric Zero-Crossing & Zero-Overlap Proof Across All 165 Relatives
        page.click("#studioExpandAllBtn")
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0058"]', timeout=8000)
        page.wait_for_timeout(250)

        expand_all_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert expand_all_geom["cardCount"] >= 85, f"Expected full House 01 expanded (>=85 household cards), got {expand_all_geom['cardCount']}"
        assert expand_all_geom["segmentCount"] >= 100, f"Expected >=100 orthogonal connector segments, got {expand_all_geom['segmentCount']}"
        assert expand_all_geom["cardOverlaps"] == [], f"Detected overlapping cards under Expand All: {expand_all_geom['cardOverlaps'][:10]}"
        assert expand_all_geom["nonOrthogonal"] == [], f"Detected non-orthogonal connectors under Expand All: {expand_all_geom['nonOrthogonal'][:10]}"
        assert expand_all_geom["crossings"] == [], f"Detected crossing connectors under Expand All: {expand_all_geom['crossings'][:10]}"

        if vp_name == "desktop_1440x900":
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr112_house01_expand_all_studio_{vp_name}.png"), full_page=False)

        # Toolbar Collapse folds House 01 cleanly back to 8 nodes
        page.click("#studioCollapseAllBtn")
        page.wait_for_timeout(200)
        assert page.locator("#familyTreeSvg #treeNodesLayer > g").count() == 8

        # Return to Full Tree & close Studio
        page.click("#resetSubtreeRootBtn")
        page.wait_for_timeout(200)
        page.click("#closeTreeStudioBtn")
        page.wait_for_timeout(150)

        # 7. Intact PR #111 Sibling Views (Botanical, Directory, Table, Relationship Calculator)
        page.click("#viewModeBotanicalBtn")
        page.wait_for_selector('#botanicalNodesLayer [data-founding-household="true"]', timeout=8000)
        page.click("#viewModeDirectoryBtn")
        page.wait_for_selector('#familyDirectoryContent [data-dir-founding-banner="true"]', timeout=8000)
        page.click("#viewModeTableBtn")
        page.wait_for_selector("#familyTableBody tr[data-table-row-id]", timeout=8000)
        assert page.locator("#tableFilterBloodlineBtn").is_visible()
        assert page.locator("#calcPrimaryLabel").is_visible()

        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 2, f"Horizontal overflow on {vp_name}: {overflow}px"

        # 8. Intact PR #110 /companion flashing Play/Pause transport cues
        page.goto(f"{live_server}/companion", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("#playPause.transport-pulse-play", timeout=10000)
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"

        assert external_cdns == [], f"External CDN requests detected on {vp_name}: {external_cdns}"
        assert console_errors == [], f"Console errors on {vp_name}: {console_errors}"
        assert page_errors == [], f"Page errors on {vp_name}: {page_errors}"
        assert http_errors == [], f"HTTP errors on {vp_name}: {http_errors}"

        context.close()
        browser.close()
