"""PR #110 verification suite:
1. Paternal-Centered Family Tree Restructure & Secondary Founder (William F. "Willie" Carmichael):
   - William Fletcher McCormick (P0005) leads as Primary Paternal Root before Mary Viola "Ola" McCormick (P0004).
   - Roderick & Dillie Gaddy McCormick (P0001/P0002) remain linked via Ola (P0004) as Maternal Bloodline Bridge.
   - All 919 original reconciled FR 2026 records (P0001..P0919, including P0007 Arvell "Son" McCormick in House 02)
     remain intact alongside newly added Secondary Founder P0920 William F. "Willie" Carmichael (1894-1941) = 920 total.
   - Idempotent boot-time DB sync/upsert upgrades pre-PR#110 SQLite databases and normalizes legacy
     `William "Willie" Carmichael` records to `William F. "Willie" Carmichael` (1894-1941) cleanly.
   - Bloodline-precedence + paternal-first + dignified `m. <Spouse>` honorable-mention metadata is exposed
     cleanly in `/api/v1/community/heritage/tree/data`.
   - Relationship Calculator accuracy (Ronnie Carmichael <-> Debora Simmons = 2nd Cousin once removed, plus
     William F. "Willie" Carmichael <-> Bertha / John Willie / Ronnie) remains intact.
2. /companion Flashing Green Start/Play -> Flashing Amber-Gold Pause Transport Cues + reduced-motion fallback.
3. All 12 dual-served HTML templates retain byte-for-byte parity, `.jpg` crests, zero external CDNs,
   zero copy-hygiene regressions, zero financial imports (AST air-gap), and 0 undocumented controls in Portal Discovery.
"""
from __future__ import annotations

import ast
import json
import pathlib
import re

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, FamilyTreePersonModel, FamilyTreeRelationshipModel
from app.domain.family_tree_service import (
    DEFAULT_SEED_PATH,
    EXTENDED_ANCHOR_TEXT,
    FORBIDDEN_LIVING_OUTPUT_KEYS,
    FOUNDING_MATRIARCH_ID,
    FOUNDING_PATRIARCH_ID,
    FOUNDERS_ANCHOR_TEXT,
    HOUSE_01_BLOODLINE_BRIDGE_ID,
    SECONDARY_FOUNDER_CARMICHAEL_CHILDREN,
    SECONDARY_FOUNDER_CARMICHAEL_ID,
    FamilyTreeService,
)
from app.main import app
from app.portal_discovery import audit_ui_lexicon_curriculum_parity, generate_inventory

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
API_V1_DIR = BACKEND_DIR / "app" / "api" / "v1"
STATIC_DIR = BACKEND_DIR / "app" / "static"

TWELVE_PORTAL_TEMPLATES = (
    "activate.html",
    "advisor.html",
    "community.html",
    "companion.html",
    "dashboard.html",
    "heritage.html",
    "heritage_tree.html",
    "home.html",
    "lineage_house.html",
    "login.html",
    "member.html",
    "tech.html",
)

FORBIDDEN_FINANCIAL_MODULES_AND_SYMBOLS = frozenset(
    {
        "CapitalLedger",
        "TwoTierRiskEnvelope",
        "AutonomousScanWorker",
        "CredentialBroker",
        "kalshi_adapter",
        "polymarket_adapter",
        "venue_router",
        "maker_execution_engine",
        "fleet_engine",
    }
)

DISALLOWED_COPY_RE = re.compile(r"\bc" + r"alm(?:ly)?\b", re.IGNORECASE)
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)\s*=\s*["']https?://""",
    re.IGNORECASE,
)


def _make_isolated_tree_service(tmp_path: pathlib.Path, name: str = "pr110_tree.db") -> FamilyTreeService:
    db_file = tmp_path / name
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    return FamilyTreeService(session_factory=session_factory, bind_engine=eng)


def test_pr110_paternal_root_ordering_maternal_bridge_and_relationship_accuracy(
    tmp_path: pathlib.Path,
) -> None:
    svc = _make_isolated_tree_service(tmp_path)
    data = svc.get_tree_data(include_reference=True)
    catalog = data["catalog_people"]
    by_id = {p["person_id"]: p for p in catalog}

    # 1. All 919 original FR 2026 records (P0001..P0919) intact + P0920 William F. "Willie" Carmichael = 920 total
    assert data["counts"]["total_people"] == 920
    assert len(catalog) == 920
    original_919_ids = {f"P{i:04d}" for i in range(1, 920)}
    assert original_919_ids <= set(by_id.keys())
    # P0007 remains Arvell "Son" McCormick (House 02, 1895-1975)
    assert by_id["P0007"]["full_name"] == 'Arvell "Son" McCormick'
    assert by_id["P0007"]["house_id"] == "HOUSE-02"
    assert by_id["P0007"]["life_span"] == "1895–1975"

    # 2. Founding Pair ordering: William Fletcher McCormick (P0005) leads BEFORE Mary Viola "Ola" McCormick (P0004)
    founders = [p for p in data["people"] if p["house_id"] == "FOUNDERS"]
    assert [f["person_id"] for f in founders] == [FOUNDING_PATRIARCH_ID, FOUNDING_MATRIARCH_ID]
    assert founders[0]["full_name"] == "William Fletcher McCormick"
    assert founders[0]["generation_label"] == "Founding Patriarch"
    assert "Primary Paternal Root" in founders[0]["lineage_role_badge"]
    assert founders[0]["is_paternal_line_head"] is True
    assert founders[0]["spouse_honorable_mention_text"] == 'm. Mary Viola "Ola" McCormick'

    assert founders[1]["full_name"] == 'Mary Viola "Ola" McCormick'
    assert founders[1]["generation_label"] == "Founding Matriarch"
    assert "Maternal Bloodline Bridge" in founders[1]["lineage_role_badge"]
    assert founders[1]["spouse_honorable_mention_text"] == "m. William Fletcher McCormick"

    # Top-level houses summary and lineage_structure reflect paternal ordering & Maternal Bloodline Bridge
    assert data["houses"][0]["house_id"] == "FOUNDERS"
    assert data["houses"][0]["house_name"].startswith("Founding Household (William Fletcher")
    ls = data["lineage_structure"]
    assert ls["ordering_rule"] == "PATERNAL_CENTERED_BLOODLINE_PRECEDENCE"
    assert ls["primary_paternal_root_id"] == FOUNDING_PATRIARCH_ID
    assert ls["founding_matriarch_id"] == FOUNDING_MATRIARCH_ID
    assert ls["maternal_bridge"]["bridge_person_id"] == FOUNDING_MATRIARCH_ID
    assert set(ls["maternal_bridge"]["extended_ancestor_ids"]) == {"P0001", "P0002"}

    # 3. Roderick & Dillie Gaddy McCormick linked cleanly via Mary Viola "Ola" McCormick as Maternal Bloodline Bridge
    assert by_id["P0001"]["maternal_bridge_via"] == FOUNDING_MATRIARCH_ID
    assert by_id["P0002"]["maternal_bridge_via"] == FOUNDING_MATRIARCH_ID
    assert by_id["P0001"]["generation_anchor"] == EXTENDED_ANCHOR_TEXT
    assert "Maternal Bloodline Bridge" in by_id["P0001"]["lineage_role_badge"]
    assert by_id["P0001"]["spouse_honorable_mention_text"] == "m. Dillie Gaddy McCormick"

    # 4. Relationship Calculator accuracy preserved across all 25 pages
    r_vs_d = svc.compute_relationship("P0028", "P0526")
    assert r_vs_d["primary_label"] == "2nd Cousin once removed"
    assert r_vs_d["a_steps"] == 4 and r_vs_d["b_steps"] == 3
    assert {a["person_id"] for a in r_vs_d["common_ancestors"]} == {"P0004", "P0005"}

    # IMG01 historical note preserved: William Fletcher vs Roderick stays MARRIED_IN
    fletcher_vs_rod = svc.compute_relationship("P0005", "P0001")
    assert fletcher_vs_rod["relationship_kind"] == "MARRIED_IN"
    assert fletcher_vs_rod["via_marriage"] is True


def test_pr110_secondary_founder_carmichael_and_idempotent_legacy_db_sync(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    # 1. Simulate a pre-PR#110 SQLite database (919 rows without P0920) AND a legacy name variant
    db_file = tmp_path / "legacy_pre_pr110.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    seed_payload = json.loads(DEFAULT_SEED_PATH.read_text(encoding="utf-8"))
    with session_factory() as db:
        for p in seed_payload["people"]:
            if p["person_id"] == SECONDARY_FOUNDER_CARMICHAEL_ID:
                continue  # Omit P0920 to simulate pre-PR#110 SQLite DB
            db.add(
                FamilyTreePersonModel(
                    person_id=p["person_id"],
                    full_name=p["full_name"],
                    given_name=p.get("given_name", ""),
                    surname=p.get("surname", ""),
                    suffix=p.get("suffix", ""),
                    nickname=p.get("nickname", ""),
                    house_id=p["house_id"],
                    generation=int(p.get("generation", 0)),
                    is_deceased=1 if p.get("is_deceased") else 0,
                    birth_year=p.get("birth_year"),
                    death_year=p.get("death_year"),
                    bio_notes=p.get("bio_notes", ""),
                    source_tag=p.get("source_tag", "SEED_V1"),
                    review_flag=p.get("review_flag", ""),
                    is_reference_branch=1 if p.get("is_reference_branch") else 0,
                    updated_by="SYSTEM_SEED",
                    updated_at_utc="2026-11-28T00:00:00+00:00",
                )
            )
        for r in seed_payload["relationships"]:
            if (
                r["person_a_id"] == SECONDARY_FOUNDER_CARMICHAEL_ID
                or r["person_b_id"] == SECONDARY_FOUNDER_CARMICHAEL_ID
            ):
                continue
            db.add(
                FamilyTreeRelationshipModel(
                    rel_id=r["rel_id"],
                    rel_type=r["rel_type"],
                    person_a_id=r["person_a_id"],
                    person_b_id=r["person_b_id"],
                    notes=r.get("notes", ""),
                    source_tag=r.get("source_tag", "SEED_V1"),
                    updated_by="SYSTEM_SEED",
                    updated_at_utc="2026-11-28T00:00:00+00:00",
                )
            )
        db.commit()

    # Booting FamilyTreeService on the existing 919-row DB automatically upserts P0920 cleanly!
    svc = FamilyTreeService(session_factory=session_factory, bind_engine=eng)
    monkeypatch.setattr("app.api.v1.social_plane_router.get_family_tree_service", lambda: svc)

    with TestClient(app) as client:
        resp = client.get("/api/v1/community/heritage/tree/data?include_reference=false")
        assert resp.status_code == 200
        payload = resp.json()

    by_id = {p["person_id"]: p for p in payload["people"]}
    willie = by_id[SECONDARY_FOUNDER_CARMICHAEL_ID]
    assert willie["full_name"] == 'William F. "Willie" Carmichael'
    assert willie["birth_year"] == 1894
    assert willie["death_year"] == 1941
    assert willie["life_span"] == "1894–1941"
    assert willie["house_id"] == "HOUSE-01"
    assert willie["is_secondary_founder"] is True
    assert willie["secondary_founder_clan"] == "Carmichael Clan"
    assert willie["lineage_role_badge"] == "Secondary Founder · Carmichael Clan"
    assert willie["generation_label"] == "Secondary Founder · Carmichael Clan · 1st Gen"
    assert willie["is_paternal_line_head"] is True
    assert willie["spouse_honorable_mention_text"] == 'm. Bertha "Bert" McCormick'

    # Bertha (House 01 Bloodline Bridge) lists William F. "Willie" Carmichael cleanly
    bertha = by_id[HOUSE_01_BLOODLINE_BRIDGE_ID]
    assert bertha["is_bloodline_member"] is True
    assert bertha["is_paternal_line_head"] is True
    assert bertha["spouse_honorable_mention_text"] == 'm. William F. "Willie" Carmichael'

    # Male bloodline leads & female bloodline leads with children expose dignified `m. <Spouse>` metadata
    assert by_id["P0007"]["spouse_honorable_mention_text"] == "m. Tessie Portia McQueen"
    assert by_id["P0007"]["is_paternal_line_head"] is True
    assert by_id["P0010"]["spouse_honorable_mention_text"] == "m. Jolly McNeil"
    assert by_id["P0010"]["is_paternal_line_head"] is True
    assert by_id["P0015"]["spouse_honorable_mention_text"] == "m. Robert Jay Brown"
    assert by_id["P0018"]["spouse_honorable_mention_text"] == "m. Gladys Bowens"
    assert by_id["P0019"]["is_bloodline_member"] is False
    assert by_id["P0019"]["is_paternal_line_head"] is False

    # Secondary Founder relationships resolve cleanly via live Relationship Calculator
    assert svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, HOUSE_01_BLOODLINE_BRIDGE_ID)["primary_label"] == "Spouse / Partner"
    for child_id in SECONDARY_FOUNDER_CARMICHAEL_CHILDREN:
        assert svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, child_id)["primary_label"] == "Parent / Child"
    assert svc.compute_relationship(SECONDARY_FOUNDER_CARMICHAEL_ID, "P0028")["primary_label"] == "Great-Grandparent / Great-Grandchild"

    # Legacy name normalization check: if a DB record has 'William "Willie" Carmichael', reboot normalizes it
    with session_factory() as db:
        row = db.get(FamilyTreePersonModel, SECONDARY_FOUNDER_CARMICHAEL_ID)
        assert row is not None
        row.full_name = 'William "Willie" Carmichael'
        row.given_name = "William"
        db.commit()
    svc2 = FamilyTreeService(session_factory=session_factory, bind_engine=eng)
    by_id_2 = {p["person_id"]: p for p in svc2.get_tree_data(include_reference=False)["people"]}
    assert by_id_2[SECONDARY_FOUNDER_CARMICHAEL_ID]["full_name"] == 'William F. "Willie" Carmichael'

    # Living-Member Privacy Guard remains strictly enforced
    for p in payload["people"]:
        for forbidden_key in FORBIDDEN_LIVING_OUTPUT_KEYS:
            assert forbidden_key not in p
        if not p["is_deceased"]:
            assert p["birth_year"] is None and p["death_year"] is None and p["privacy_protected"] is True


def test_pr110_companion_transport_cues_parity_crests_copy_hygiene_and_inventory() -> None:
    companion_html = (API_V1_DIR / "companion.html").read_text(encoding="utf-8")
    tree_html = (API_V1_DIR / "heritage_tree.html").read_text(encoding="utf-8")

    # 1. /companion flashing green Start/Play -> flashing amber-gold Pause cues + reduced-motion fallback + Marcus default
    for token in (
        ".transport-pulse-play",
        ".transport-pulse-pause",
        "@keyframes transportPulsePlay",
        "@keyframes transportPulsePause",
        "@media(prefers-reduced-motion:reduce)",
        "function syncTransportCueClasses()",
        'id="playPause" type="button" class="transport-pulse-play"',
        'id="theaterPlayPauseBtn" type="button" class="theater-play-btn transport-pulse-play"',
        'id="onboardingPlayPauseBtn" type="button" class="theater-play-btn transport-pulse-play"',
        "studio:mentor_m_aa",
    ):
        assert token in companion_html, f"Missing PR #110 transport cue token in companion.html: {token}"

    # 2. heritage_tree.html paternal-centered structure + Secondary Founder + Maternal Bridge tokens
    for token in (
        "comparePaternalPriority",
        "isSecondaryFounderPerson",
        "Secondary Founder · Carmichael Clan",
        "Primary Paternal Root",
        "Maternal Bloodline Bridge",
        'William F. "Willie" Carmichael',
    ):
        assert token in tree_html, f"Missing PR #110 heritage tree token in heritage_tree.html: {token}"

    # 3. 12/12 dual-served HTML template byte-for-byte parity, .jpg crests, zero CDNs, zero copy-hygiene matches
    for filename in TWELVE_PORTAL_TEMPLATES:
        api_path = API_V1_DIR / filename
        static_path = STATIC_DIR / filename
        assert api_path.is_file() and static_path.is_file()
        api_bytes = api_path.read_bytes()
        static_bytes = static_path.read_bytes()
        assert api_bytes == static_bytes, f"Byte-for-byte parity drift on {filename}"
        text = api_bytes.decode("utf-8")
        assert EXTERNAL_CDN_RE.search(text) is None, f"External CDN tag detected in {filename}"
        assert DISALLOWED_COPY_RE.search(text) is None, f"Disallowed copy match detected in {filename}"
        assert "carmichael_crest.jpg" in text and "mccormick_crest.jpg" in text, (
            f"Permanent .jpg crests missing from {filename}"
        )

    # 4. Social-plane AST financial air-gap check
    for path in (
        BACKEND_DIR / "app" / "domain" / "family_tree_service.py",
        BACKEND_DIR / "app" / "api" / "v1" / "social_plane_router.py",
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.update(alias.name.split("."))
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.update(node.module.split("."))
                for alias in node.names:
                    imported.add(alias.name)
        leaked = imported & FORBIDDEN_FINANCIAL_MODULES_AND_SYMBOLS
        assert not leaked, f"Financial air-gap violation in {path.name}: {leaked}"

    # 5. Portal Discovery inventory parity PASS (0 undocumented controls)
    report = audit_ui_lexicon_curriculum_parity(REPO_ROOT)
    assert report["passed"] is True, f"Portal Discovery parity failed: {report}"
    assert report["undocumented_controls"] == []
    assert generate_inventory(REPO_ROOT) == (
        REPO_ROOT / "docs" / "PORTAL_COMPONENT_INVENTORY.md"
    ).read_text(encoding="utf-8")
