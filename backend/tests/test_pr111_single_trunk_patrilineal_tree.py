"""PR #111: Single-Trunk Biblical Patrilineal Family Tree, Affinity Relationship Calculator & Parity Tests."""
from __future__ import annotations

import ast
import pathlib
import re

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.domain.family_tree_service import (
    EXTENDED_ANCHOR_TEXT,
    FORBIDDEN_LIVING_OUTPUT_KEYS,
    FOUNDERS_ANCHOR_TEXT,
    FOUNDING_MATRIARCH_ID,
    FOUNDING_PATRIARCH_ID,
    HOUSE_01_BLOODLINE_BRIDGE_ID,
    SECONDARY_FOUNDER_CARMICHAEL_CHILDREN,
    SECONDARY_FOUNDER_CARMICHAEL_ID,
    FamilyTreeService,
)
from app.domain.heritage_community_service import HOUSE_HERALDRY_META, SEEDED_HOUSES, SEEDED_SURNAMES
from app.main import app
from app.db.models import Base
from app.portal_discovery import audit_ui_lexicon_curriculum_parity

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
API_V1_DIR = REPO_ROOT / "backend" / "app" / "api" / "v1"
STATIC_DIR = REPO_ROOT / "backend" / "app" / "static"

ALL_12_HTML_TEMPLATES = (
    "login.html",
    "activate.html",
    "home.html",
    "dashboard.html",
    "member.html",
    "tech.html",
    "advisor.html",
    "lineage_house.html",
    "community.html",
    "heritage.html",
    "heritage_tree.html",
    "companion.html",
)

DISALLOWED_COPY_RE = re.compile(r"\bc" + r"alm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)\s*=\s*["']https?://""",
    re.IGNORECASE,
)


def _make_isolated_tree_service(tmp_path: pathlib.Path) -> FamilyTreeService:
    db_file = tmp_path / "pr111_tree.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    return FamilyTreeService(session_factory=session_factory, bind_engine=eng)


def test_pr111_single_trunk_view_model_canonical_labels_and_house01_breadcrumbs(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    svc = _make_isolated_tree_service(tmp_path)
    monkeypatch.setattr("app.api.v1.social_plane_router.get_family_tree_service", lambda: svc)

    data = svc.get_tree_data(include_reference=True)
    catalog = data["catalog_people"]
    by_id = {p["person_id"]: p for p in catalog}

    # 1. All 920 independent SQLite records preserved (P0001..P0920)
    assert data["counts"]["total_people"] == 920
    assert len(catalog) == 920
    assert {f"P{i:04d}" for i in range(1, 921)} == set(by_id.keys())

    # 2. Single-trunk Biblical patrilineal metadata & canonical generation_anchor
    assert FOUNDERS_ANCHOR_TEXT == 'Founding Patriarch & Matriarch (William Fletcher & Mary Viola "Ola" McCormick)'
    assert data["houses"][0]["house_id"] == "FOUNDERS"
    assert data["houses"][0]["house_name"] == 'Founding Household (William Fletcher & Mary Viola "Ola" McCormick)'
    ls = data["lineage_structure"]
    assert ls["tree_layout"] == "SINGLE_TRUNK_BIBLICAL_PATRILINEAL"
    assert ls["founding_household_title"] == "Founding Household"
    assert ls["primary_paternal_root_id"] == FOUNDING_PATRIARCH_ID
    assert ls["founding_matriarch_id"] == FOUNDING_MATRIARCH_ID
    assert ls["secondary_founder"]["person_id"] == SECONDARY_FOUNDER_CARMICHAEL_ID
    assert ls["secondary_founder"]["generation_label"] == "Secondary Founder · Carmichael Clan · 1st Gen"

    # 3. Canonical P0920 Secondary Founder badge override ahead of generic married-in fallback
    willie = by_id[SECONDARY_FOUNDER_CARMICHAEL_ID]
    assert willie["full_name"] == 'William F. "Willie" Carmichael'
    assert willie["life_span"] == "1894–1941"
    assert willie["generation_label"] == "Secondary Founder · Carmichael Clan · 1st Gen"
    assert willie["lineage_role_badge"] == "Secondary Founder · Carmichael Clan"
    assert willie["generation_anchor"] == FOUNDERS_ANCHOR_TEXT
    assert willie["lineage_display_priority"] == 9

    # Multi-spouse formatting uses `m. Spouse 1 · Spouse 2`
    assert " · " in by_id["P0009"]["spouse_honorable_mention_text"]
    assert by_id["P0009"]["spouse_honorable_mention_text"].startswith("m. ")

    # 4. House 01 subtree spin-off breadcrumbs trace cleanly through P0006 to Founding Household
    with TestClient(app) as client:
        for root_pid in (HOUSE_01_BLOODLINE_BRIDGE_ID, SECONDARY_FOUNDER_CARMICHAEL_ID):
            resp = client.get(f"/api/v1/community/heritage/tree/subtree?root_person_id={root_pid}")
            assert resp.status_code == 200
            sub = resp.json()
            assert [c["label"] for c in sub["breadcrumbs"]] == [
                "Founding Household",
                "House 01 · Carmichael Clan",
            ]
            sub_ids = {p["person_id"] for p in sub["people"]}
            assert SECONDARY_FOUNDER_CARMICHAEL_ID in sub_ids
            assert HOUSE_01_BLOODLINE_BRIDGE_ID in sub_ids
            for child_id in SECONDARY_FOUNDER_CARMICHAEL_CHILDREN:
                assert child_id in sub_ids

        jwc_resp = client.get("/api/v1/community/heritage/tree/subtree/P0018")
        assert jwc_resp.status_code == 200
        assert [c["label"] for c in jwc_resp.json()["breadcrumbs"]] == [
            "Founding Household",
            "House 01 · Carmichael Clan",
            "John Willie Carmichael",
        ]

    # 5. Living-Member Privacy Guard remains airtight across all 920 records
    for p in catalog:
        for forbidden_key in FORBIDDEN_LIVING_OUTPUT_KEYS:
            assert forbidden_key not in p
        if not p["is_deceased"]:
            assert p["birth_year"] is None
            assert p["death_year"] is None
            assert p["life_span"] == ""
            assert p["privacy_protected"] is True


def test_pr111_relationship_calculator_maternal_bridge_and_secondary_founder_affinity(
    tmp_path: pathlib.Path,
) -> None:
    svc = _make_isolated_tree_service(tmp_path)

    # 1. Cross-branch 12 Houses <-> Roderick & Dillie Children II-IX explicitly labels P0004 hop as Maternal Bloodline Bridge
    cross = svc.compute_relationship("P0018", "P0706")
    assert cross["relationship_kind"] == "BLOODLINE"
    assert cross["primary_label"] == "2nd Cousin"
    assert {a["person_id"] for a in cross["common_ancestors"]} == {"P0001", "P0002"}
    path_a_ids = [n["person_id"] for n in cross["path_a"]]
    assert FOUNDING_MATRIARCH_ID in path_a_ids
    assert FOUNDING_PATRIARCH_ID not in path_a_ids  # Never substitute P0005 on Roderick maternal bridge!
    ola_hop = next(n for n in cross["path_a"] if n["person_id"] == FOUNDING_MATRIARCH_ID)
    assert ola_hop["full_name"] == 'Mary Viola "Ola" McCormick (Maternal Bloodline Bridge)'
    assert ola_hop["is_maternal_bridge_hop"] is True
    assert "Maternal Bloodline Bridge" in cross["plain_english_story"]

    # Deeper cross-branch descendant also labels P0004 Maternal Bloodline Bridge without substituting P0005
    cross_deep = svc.compute_relationship("P0028", "P0706")
    assert cross_deep["relationship_kind"] == "BLOODLINE"
    assert any(
        n["person_id"] == FOUNDING_MATRIARCH_ID
        and n["full_name"] == 'Mary Viola "Ola" McCormick (Maternal Bloodline Bridge)'
        and n["is_maternal_bridge_hop"] is True
        for n in cross_deep["path_a"]
    )
    assert all(n["person_id"] != FOUNDING_PATRIARCH_ID for n in cross_deep["path_a"])

    # 2. Two House 01 Carmichael descendants list Willie & Bertha together as shared House 01 founders
    h01_sibs = svc.compute_relationship("P0018", "P0087")
    assert h01_sibs["primary_label"] == "Sibling"
    assert [a["person_id"] for a in h01_sibs["common_ancestors"]] == [
        SECONDARY_FOUNDER_CARMICHAEL_ID,
        HOUSE_01_BLOODLINE_BRIDGE_ID,
    ]
    assert 'William F. "Willie" Carmichael & Bertha "Bert" McCormick' in h01_sibs["plain_english_story"]
    assert "House 01 founders" in h01_sibs["plain_english_story"]

    # 3. P0920 queried against Houses 02-12 resolves spousal-affinity via P0006 (never bare DISCONNECTED)
    willie_vs_arvell = svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, "P0007")
    assert willie_vs_arvell["relationship_kind"] == "MARRIED_IN"
    assert willie_vs_arvell["via_marriage"] is True
    assert "Brother-in-Law" in willie_vs_arvell["primary_label"]
    assert "Secondary Founder of the Carmichael Clan" in willie_vs_arvell["plain_english_story"]
    assert 'Bertha "Bert" McCormick' in willie_vs_arvell["plain_english_story"]
    assert "brother-in-law" in willie_vs_arvell["plain_english_story"].lower()

    willie_vs_debora = svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, "P0526")
    assert willie_vs_debora["relationship_kind"] == "MARRIED_IN"
    assert willie_vs_debora["via_marriage"] is True
    assert "Great-Uncle" in willie_vs_debora["primary_label"]
    assert "Secondary Founder of the Carmichael Clan" in willie_vs_debora["plain_english_story"]
    assert 'Bertha "Bert" McCormick' in willie_vs_debora["plain_english_story"]
    assert "great-uncle by marriage" in willie_vs_debora["plain_english_story"].lower()

    # Extended in-law vs P0920 also resolves via Bertha rather than DISCONNECTED
    willie_vs_tessie = svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, "P0184")
    assert willie_vs_tessie["relationship_kind"] == "MARRIED_IN_EXTENDED"
    assert willie_vs_tessie["via_marriage"] is True
    assert 'Bertha "Bert" McCormick' in willie_vs_tessie["plain_english_story"]

    # 4. Canonical cross-house 12-House bloodline math stays intact
    ronnie_vs_debora = svc.compute_relationship("P0028", "P0526")
    assert ronnie_vs_debora["primary_label"] == "2nd Cousin once removed"
    assert ronnie_vs_debora["a_steps"] == 4 and ronnie_vs_debora["b_steps"] == 3
    assert {a["person_id"] for a in ronnie_vs_debora["common_ancestors"]} == {
        FOUNDING_PATRIARCH_ID,
        FOUNDING_MATRIARCH_ID,
    }
    assert ronnie_vs_debora["person_a"]["generation_anchor"] == FOUNDERS_ANCHOR_TEXT
    cat_by_id = {p["person_id"]: p for p in svc.get_tree_data(include_reference=True)["catalog_people"]}
    assert cat_by_id["P0001"]["generation_anchor"] == EXTENDED_ANCHOR_TEXT


def test_pr111_descriptors_templates_parity_privacy_airgap_and_portal_discovery() -> None:
    # 1. Hall of Arms descriptors reflect unified patriarch/matriarch/secondary-founder naming & SAC motto
    assert "William F." in HOUSE_HERALDRY_META[1]["lineage_descent"]
    assert "Secondary Founder" in HOUSE_HERALDRY_META[1]["lineage_descent"]
    assert HOUSE_HERALDRY_META[1]["motto"] == "IEHOVA SEMPER VIGILANS"
    assert "Secondary Founder" in SEEDED_HOUSES[0]["founding_branch"]
    assert "William Fletcher McCormick" in SEEDED_HOUSES[0]["history_body"]
    carmichael_surname = next(s for s in SEEDED_SURNAMES if s[0] == "Carmichael")
    assert "Secondary Founder" in carmichael_surname[3]
    assert "Secondary Founder" in carmichael_surname[4]
    mccormick_surname = next(s for s in SEEDED_SURNAMES if s[0] == "McCormick")
    assert "William Fletcher McCormick" in mccormick_surname[3]

    # 2. heritage_tree.html contains single-trunk patrilineal architecture, filter pills & print headers
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")
    for token in (
        "data-founding-household",
        "data-single-trunk-line",
        "data-house01-unified",
        "data-maternal-bridge-btn",
        "Maternal Bridge: Roderick & Dillie Gaddy ↗",
        'id="tableFilterAllBtn"',
        'id="tableFilterBloodlineBtn"',
        "All 920 Records (incl. Spouses)",
        "Bloodline &amp; Founders Only",
        'Founding Patriarch: William Fletcher McCormick (m. Mary Viola "Ola" McCormick)',
        'House 01 · Carmichael Clan — Secondary Founder: William F. "Willie" Carmichael (via Bertha "Bert" McCormick)',
    ):
        assert token in tree_html, f"Missing PR #111 token in heritage_tree.html: {token}"

    # 3. PR #110 /companion flashing transport cues + PR #107 Marcus default intact
    companion_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    for token in (".transport-pulse-play", ".transport-pulse-pause", "studio:mentor_m_aa"):
        assert token in companion_html, f"Missing preserved /companion token: {token}"

    # 4. 12/12 byte-for-byte parity, zero external CDNs, permanent .jpg crests, PR #102 copy hygiene
    for fname in ALL_12_HTML_TEMPLATES:
        api_path = API_V1_DIR / fname
        static_path = STATIC_DIR / fname
        api_bytes = api_path.read_bytes()
        assert api_bytes == static_path.read_bytes(), f"Template parity drift: {fname}"
        txt = api_bytes.decode("utf-8")
        assert not EXTERNAL_CDN_RE.search(txt), f"External CDN tag detected in {fname}"
        assert not DISALLOWED_COPY_RE.search(txt), f"Disallowed copy token in {fname}"
        assert "carmichael_crest.jpg" in txt and "mccormick_crest.jpg" in txt

    # Check Python services for copy hygiene too
    for svc_path in (
        REPO_ROOT / "backend" / "app" / "domain" / "family_tree_service.py",
        REPO_ROOT / "backend" / "app" / "domain" / "heritage_community_service.py",
    ):
        assert not DISALLOWED_COPY_RE.search(svc_path.read_text(encoding="utf-8")), f"Copy violation in {svc_path.name}"

    # 5. AST financial air-gap on family_tree_service.py & heritage_community_service.py
    forbidden_imports = {
        "accounting",
        "ledger",
        "waterfall",
        "ifas",
        "execution",
        "trading",
        "collector",
        "credential_broker",
    }
    for svc_path in (
        REPO_ROOT / "backend" / "app" / "domain" / "family_tree_service.py",
        REPO_ROOT / "backend" / "app" / "domain" / "heritage_community_service.py",
    ):
        tree = ast.parse(svc_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod_name = (
                    (node.module or "")
                    if isinstance(node, ast.ImportFrom)
                    else " ".join(a.name for a in node.names)
                ).lower()
                for bad in forbidden_imports:
                    assert bad not in mod_name, f"Financial air-gap violation in {svc_path.name}: {mod_name}"

    # 6. Portal Discovery UI-to-Lexicon-to-Curriculum parity passes with 0 undocumented controls
    parity = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert parity["passed"] is True, f"Portal Discovery parity failed: {parity}"
    assert parity["undocumented_controls"] == []
