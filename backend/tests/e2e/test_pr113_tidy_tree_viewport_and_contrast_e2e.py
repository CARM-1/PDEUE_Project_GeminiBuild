"""PR #113 Playwright E2E Verification: 1-Tier House Chip Expansion, Smooth Viewport Auto-Center,
Compact Tidy-Tree Spacing, Readable 0.65 Dimmed Contrast, Root-Focus Non-Dimming Guard,
Auto-Clearing Highlights & Intact PR #112 / PR #111 / PR #110 Guarantees."""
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
SCREENSHOTS_DIR = REPO_ROOT / "artifacts" / "playwright_screenshots" / "pr113_tidy_tree"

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

    with tempfile.TemporaryDirectory(prefix="pdeue_pr113_e2e_") as tmpdir:
        db_path = pathlib.Path(tmpdir) / "pr113_e2e.db"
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

  const cardOverlaps = [];
  for (let i = 0; i < cards.length; i++) {
    for (let j = i + 1; j < cards.length; j++) {
      const a = cards[i], b = cards[j];
      if (a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y) {
        cardOverlaps.push([a.cardId, b.cardId]);
      }
    }
  }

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


VIEWPORT_VISIBILITY_JS = """(personIds) => {
  const vp = document.getElementById('treeViewport');
  const vpRect = vp.getBoundingClientRect();
  const res = {
    vpRect: { left: vpRect.left, right: vpRect.right, top: vpRect.top, bottom: vpRect.bottom, w: vpRect.width, h: vpRect.height },
    scrollLeft: vp.scrollLeft,
    scrollTop: vp.scrollTop,
    items: {}
  };
  personIds.forEach(pid => {
    const el = document.querySelector('#familyTreeSvg #treeNodesLayer > [data-person-id="' + pid + '"]');
    if (!el) {
      res.items[pid] = { present: false, inViewport: false };
      return;
    }
    const r = el.getBoundingClientRect();
    const horizOverlap = Math.min(r.right, vpRect.right) - Math.max(r.left, vpRect.left);
    const vertOverlap = Math.min(r.bottom, vpRect.bottom) - Math.max(r.top, vpRect.top);
    res.items[pid] = {
      present: true,
      inViewport: horizOverlap > 12 && vertOverlap > 12,
      fullyInViewport: r.left >= vpRect.left - 4 && r.right <= vpRect.right + 4 && r.top >= vpRect.top - 4 && r.bottom <= vpRect.bottom + 4,
      rect: { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), bottom: Math.round(r.bottom) }
    };
  });
  return res;
}"""


@pytest.mark.parametrize("vp_name,vp_size", list(VIEWPORTS.items()))
def test_pr113_one_tier_house_expand_auto_center_and_contrast_e2e(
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

        # 1. Clean Default Full-Tree State: Founding Household + 12 collapsed Houses visible immediately
        page.goto(f"{live_server}/community/heritage/tree", wait_until="networkidle", timeout=20000)
        page.wait_for_selector('#familyTreeSvg [data-founding-household="true"]', timeout=10000)
        page.wait_for_selector('#familyTreeSvg [data-house01-unified="true"]', timeout=10000)
        page.wait_for_timeout(200)

        init_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert init_geom["cardCount"] == 13, f"Expected 13 default nodes (Founding + 12 Houses), got {init_geom['cardCount']}"
        assert init_geom["cardOverlaps"] == []
        assert init_geom["nonOrthogonal"] == []
        assert init_geom["crossings"] == []

        init_vis = page.evaluate(VIEWPORT_VISIBILITY_JS, ["P0005"])
        assert init_vis["items"]["P0005"]["inViewport"] is True, f"Founding Household must be framed in view on initial load: {init_vis}"
        # At least one House card sits directly visible below Founding Household (zero blank Gen-1 gap)
        visible_house_count = page.evaluate(
            """() => {
              const vpRect = document.getElementById('treeViewport').getBoundingClientRect();
              const nodes = Array.from(document.querySelectorAll('#familyTreeSvg #treeNodesLayer > g'));
              return nodes.filter(g => {
                if (g.getAttribute('data-founding-household') === 'true') return false;
                const r = g.getBoundingClientRect();
                return Math.min(r.right, vpRect.right) - Math.max(r.left, vpRect.left) > 12 &&
                       Math.min(r.bottom, vpRect.bottom) - Math.max(r.top, vpRect.top) > 12;
              }).length;
            }"""
        )
        assert visible_house_count >= 1, "Top House cards must be visible directly below Founding Household on load"

        # 2. Root Focus Non-Dimming Guard (Full Tree): hovering OR clicking Founding Household NEVER dims descendants
        page.evaluate(
            """() => {
              const root = document.querySelector('#familyTreeSvg [data-founding-household="true"]');
              root.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
            }"""
        )
        page.wait_for_timeout(160)
        root_hover = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const h01 = svg.querySelector('#treeNodesLayer > [data-person-id="P0920"]');
              const h02 = svg.querySelector('#treeNodesLayer > [data-person-id="P0007"]');
              return {
                highlightMode: svg.classList.contains('lineage-highlight-mode'),
                h01Opacity: h01 ? parseFloat(getComputedStyle(h01).opacity) : null,
                h02Opacity: h02 ? parseFloat(getComputedStyle(h02).opacity) : null,
              };
            }"""
        )
        assert root_hover["highlightMode"] is False, f"Hovering Founding Household must NOT dim tree: {root_hover}"
        assert root_hover["h01Opacity"] == 1.0 and root_hover["h02Opacity"] == 1.0

        # Click Founding Household -> close drawer -> still zero dimming
        page.locator('#familyTreeSvg [data-founding-household="true"]').click(force=True)
        page.wait_for_timeout(180)
        assert page.locator("#personDetailCard").evaluate("el => el.classList.contains('open')")
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(140)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        assert page.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#familyTreeSvg #treeNodesLayer > [data-person-id=\"P0920\"]')).opacity)") == 1.0

        # 3. 1-Tier Expansion + Smooth Auto-Center on House 01 Chip Click
        house01_children = ["P0018", "P0087", "P0123", "P0143", "P0155", "P0158", "P0175"]
        page.locator('[data-house-toggle="HOUSE-01"]').click()
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0018"]', timeout=8000)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0143"]', timeout=8000)
        # Allow smooth viewport pan/auto-center to settle cleanly
        page.wait_for_timeout(550)

        h01_1tier_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert h01_1tier_geom["cardCount"] == 20, (
            f"Clicking House 01 chip must expand ONLY 1st-tier children (1 Founding + 12 Houses + 7 Gen-2 = 20), "
            f"got {h01_1tier_geom['cardCount']}"
        )
        assert h01_1tier_geom["cardOverlaps"] == [], f"Overlapping cards after House 01 chip click: {h01_1tier_geom['cardOverlaps']}"
        assert h01_1tier_geom["nonOrthogonal"] == []
        assert h01_1tier_geom["crossings"] == [], f"Crossing edges after House 01 chip click: {h01_1tier_geom['crossings']}"

        # Verify Gen-3+ descendants remain folded and Gen-2 parents expose + Expand (N) toggles
        assert page.locator('#familyTreeSvg [data-person-id="P0026"]').count() == 0
        assert page.locator('#familyTreeSvg [data-person-id="P0058"]').count() == 0
        jwc_toggle = page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]')
        assert jwc_toggle.count() == 1
        assert jwc_toggle.get_attribute("data-branch-expanded") == "false"
        assert "+ Expand (4)" in (jwc_toggle.text_content() or "")

        # Verify viewport auto-centered cleanly on William F. "Willie" Carmichael (P0920) & his direct children
        h01_vis = page.evaluate(VIEWPORT_VISIBILITY_JS, ["P0920"] + house01_children)
        assert h01_vis["items"]["P0920"]["inViewport"] is True, f"House 01 head P0920 must be visible inside viewport after chip click on {vp_name}: {h01_vis}"
        visible_direct_kids = [pid for pid in house01_children if h01_vis["items"][pid]["inViewport"]]
        assert len(visible_direct_kids) >= 1, f"Direct Gen-2 children of House 01 must be visible inside viewport on {vp_name}: {h01_vis}"
        if vp_name == "desktop_1440x900":
            assert len(visible_direct_kids) >= 5, f"Desktop viewport should frame House 01's compact Gen-2 row cleanly: {h01_vis}"

        page.locator("#treeViewport").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(SCREENSHOTS_DIR / f"pr113_house01_1tier_autocenter_{vp_name}.png"), full_page=False)

        # 4. Clicking + Expand (4) on Gen-2 parent (P0018) opens ONLY 1 tier (4 Gen-3 children) & auto-centers
        jwc_toggle.click(force=True)
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0026"]', timeout=6000)
        page.wait_for_timeout(500)

        jwc_geom = page.evaluate(GEOMETRY_AUDIT_JS)
        assert jwc_geom["cardCount"] == 24, f"Expected 20 + 4 immediate children of P0018 = 24 nodes, got {jwc_geom['cardCount']}"
        assert jwc_geom["cardOverlaps"] == []
        assert jwc_geom["nonOrthogonal"] == []
        assert jwc_geom["crossings"] == []
        assert page.locator('#familyTreeSvg [data-person-id="P0028"]').count() == 0  # Gen-4 still folded
        assert page.locator('#familyTreeSvg [data-person-id="P0058"]').count() == 0  # Gen-4 still folded

        jwc_vis = page.evaluate(VIEWPORT_VISIBILITY_JS, ["P0018", "P0020", "P0026", "P0040", "P0056"])
        assert jwc_vis["items"]["P0018"]["inViewport"] is True, f"P0018 should stay visible in viewport after + Expand: {jwc_vis}"
        assert any(jwc_vis["items"][cid]["inViewport"] for cid in ("P0020", "P0026", "P0040", "P0056")), f"Newly revealed children of P0018 should be visible: {jwc_vis}"

        # 5. Readable Dimmed Opacity Floor (>= 0.65, never 0.35) + Auto-Clear on Controls
        page.evaluate(
            """() => {
              const el = document.querySelector('#familyTreeSvg #treeNodesLayer > [data-person-id="P0026"]');
              el.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
            }"""
        )
        page.wait_for_timeout(220)
        contrast_state = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const activeIds = Array.from(svg.querySelectorAll('#treeNodesLayer > g.lineage-track-active'))
                .map(el => el.getAttribute('data-person-id')).sort();
              const dimmedCard = svg.querySelector('#treeNodesLayer > [data-person-id="P0143"]');
              const dimmedConn = svg.querySelector('#treeEdgesLayer path.classic-connector:not(.lineage-track-active)');
              const activeCard = svg.querySelector('#treeNodesLayer > [data-person-id="P0026"]');
              return {
                highlightMode: svg.classList.contains('lineage-highlight-mode'),
                activeIds,
                activeOpacity: activeCard ? parseFloat(getComputedStyle(activeCard).opacity) : null,
                dimmedCardOpacity: dimmedCard ? parseFloat(getComputedStyle(dimmedCard).opacity) : null,
                dimmedConnOpacity: dimmedConn ? parseFloat(getComputedStyle(dimmedConn).opacity) : null,
              };
            }"""
        )
        assert contrast_state["highlightMode"] is True
        assert contrast_state["activeIds"] == ["P0005", "P0018", "P0026", "P0920"], f"Unexpected ancestor track: {contrast_state}"
        assert contrast_state["activeOpacity"] == 1.0
        assert contrast_state["dimmedCardOpacity"] is not None and 0.64 <= contrast_state["dimmedCardOpacity"] <= 0.72, (
            f"Dimmed card opacity must be readable ~0.65 (never 0.35): {contrast_state}"
        )
        assert contrast_state["dimmedConnOpacity"] is not None and 0.64 <= contrast_state["dimmedConnOpacity"] <= 0.72, (
            f"Dimmed connector opacity must be readable ~0.65 (never 0.35): {contrast_state}"
        )

        if vp_name == "desktop_1440x900":
            page.screenshot(path=str(SCREENSHOTS_DIR / f"pr113_readable_contrast_highlight_{vp_name}.png"), full_page=False)

        # Pin highlight via click on P0026 -> close drawer -> verify auto-clear on Fit to Screen
        page.locator('#familyTreeSvg [data-person-id="P0026"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.click("#treeZoomResetBtn")  # Fit to Screen
        page.wait_for_timeout(150)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')"), (
            "Fit to Screen must auto-clear lingering lineage highlight"
        )

        # Re-pin highlight -> verify auto-clear on House chip click
        page.locator('#familyTreeSvg [data-person-id="P0026"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.locator('[data-house-toggle="HOUSE-02"]').click()
        page.wait_for_timeout(200)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')"), (
            "Clicking a House chip must auto-clear lingering lineage highlight"
        )

        # Re-pin highlight -> verify auto-clear on − Collapse toggle
        page.locator('#familyTreeSvg [data-person-id="P0026"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.locator('#familyTreeSvg [data-branch-toggle-id="P0018"]').click(force=True)
        page.wait_for_timeout(200)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')"), (
            "Branch toggle must auto-clear lingering lineage highlight"
        )

        # Collapse Houses returns cleanly to 13 default nodes with Founding Household visible
        page.click("#treeCollapseAllBtn")
        page.wait_for_timeout(220)
        assert page.locator("#familyTreeSvg #treeNodesLayer > g").count() == 13
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        collapsed_vis = page.evaluate(VIEWPORT_VISIBILITY_JS, ["P0005"])
        assert collapsed_vis["items"]["P0005"]["inViewport"] is True

        # 6. Full-Screen Studio: Entering/Exiting Studio, Active Root Non-Dimming, Reset View, Expand All & Collapse
        page.locator('#familyTreeSvg [data-person-id="P0920"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.click("#openTreeStudioBtn")
        page.wait_for_selector("#treeStudioModal.open", timeout=6000)
        page.wait_for_timeout(160)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')"), (
            "Entering Full-Screen Studio must auto-clear lingering highlight"
        )

        # Spin off House 01 inside Studio -> hovering/clicking active House root (P0920) must NOT dim Gen-2 children
        page.evaluate("() => spinOffBranch('P0920', true)")
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0018"]', timeout=8000)
        page.wait_for_timeout(200)
        page.evaluate(
            """() => {
              const root = document.querySelector('#familyTreeSvg #treeNodesLayer > [data-person-id="P0920"]');
              root.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
            }"""
        )
        page.wait_for_timeout(160)
        studio_root_hover = page.evaluate(
            """() => {
              const svg = document.getElementById('familyTreeSvg');
              const kid = svg.querySelector('#treeNodesLayer > [data-person-id="P0018"]');
              return {
                highlightMode: svg.classList.contains('lineage-highlight-mode'),
                kidOpacity: kid ? parseFloat(getComputedStyle(kid).opacity) : null,
              };
            }"""
        )
        assert studio_root_hover["highlightMode"] is False, f"Hovering active Sub-Tree root must NOT dim children: {studio_root_hover}"
        assert studio_root_hover["kidOpacity"] == 1.0

        # Pin highlight on Gen-2 child P0018 -> Reset View clears highlight
        page.locator('#familyTreeSvg [data-person-id="P0018"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        assert page.evaluate("() => document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        page.click("#studioResetViewBtn")
        page.wait_for_timeout(150)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")

        # Pin highlight -> Expand All inside Studio clears highlight & expands full House 01 recursively with 0 crossings
        page.locator('#familyTreeSvg [data-person-id="P0018"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        page.click("#studioExpandAllBtn")
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0058"]', timeout=8000)
        page.wait_for_timeout(200)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')")
        sub_all = page.evaluate(GEOMETRY_AUDIT_JS)
        assert sub_all["cardCount"] >= 85
        assert sub_all["cardOverlaps"] == []
        assert sub_all["nonOrthogonal"] == []
        assert sub_all["crossings"] == []

        # Collapse inside Studio -> pin highlight -> Exit Studio clears highlight
        page.click("#studioCollapseAllBtn")
        page.wait_for_timeout(180)
        assert page.locator("#familyTreeSvg #treeNodesLayer > g").count() == 8
        page.locator('#familyTreeSvg [data-person-id="P0018"]').click(force=True)
        page.wait_for_timeout(160)
        page.click("#closePersonDrawerBtn")
        page.wait_for_timeout(120)
        page.click("#closeTreeStudioBtn")
        page.wait_for_timeout(180)
        assert page.evaluate("() => !document.getElementById('familyTreeSvg').classList.contains('lineage-highlight-mode')"), (
            "Exiting Full-Screen Studio must auto-clear lingering highlight"
        )

        # Return to Full Tree & verify explicit Expand All Houses expands recursively then Collapse Houses resets cleanly
        page.click("#resetSubtreeRootBtn")
        page.wait_for_timeout(200)
        page.click("#treeExpandAllBtn")
        page.wait_for_selector('#familyTreeSvg [data-person-id="P0058"]', timeout=10000)
        page.wait_for_timeout(250)
        assert page.locator("#familyTreeSvg #treeNodesLayer > g").count() >= 100
        page.click("#treeCollapseAllBtn")
        page.wait_for_timeout(220)
        assert page.locator("#familyTreeSvg #treeNodesLayer > g").count() == 13

        # 7. Intact PR #111 views & PR #110 /companion flashing Play/Pause cues + Marcus default
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 2, f"Horizontal overflow on {vp_name}: {overflow}px"

        page.goto(f"{live_server}/companion", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("#playPause.transport-pulse-play", timeout=10000)
        assert page.locator("#voiceSelect").input_value() == "studio:mentor_m_aa"

        assert external_cdns == [], f"External CDN requests detected on {vp_name}: {external_cdns}"
        assert console_errors == [], f"Console errors on {vp_name}: {console_errors}"
        assert page_errors == [], f"Page errors on {vp_name}: {page_errors}"
        assert http_errors == [], f"HTTP errors on {vp_name}: {http_errors}"

        context.close()
        browser.close()
