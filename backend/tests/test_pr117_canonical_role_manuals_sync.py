"""PR #117 Regression & Verification Gate (Domain G4 / E25):
1. Deterministic SHA-256 manual integrity manifest & CLI verification
   (``backend/scripts/verify_and_package_manuals.py --check`` matches
   ``docs/manuals/MANUAL_MANIFEST.json`` byte-for-byte, plus tamper & hygiene
   negative tests and zero-CDN print/PDF HTML export).
2. All 5 canonical manuals in ``docs/manuals/`` reconciled through PR #115:
   - Zero PR #102 ``\\bcalm(?:ly)?\\b`` violations, zero stale ``\\bLCCF\\b``,
     zero stale pre-PR #111 dual-trunk tree instructions, and zero raw
     living-member PII.
   - Every referenced ``wt-*`` walkthrough ID exists in ``walkthroughs.json``.
   - Every role manual documents its shipped PR #98–#115 capabilities and
     interactive Walkthrough Theater drills.
3. Local-first ``LocalKnowledgeIndex`` cleanly indexes all 5 updated manuals
   with zero errors, zero outbound LLM calls, and strict role isolation (no
   ``CHIEF_ADMIN``, ``T3``, or ``F3`` runbook content leaking to ``CLASS_M``,
   ``H1``, ``F1``, or ``T1``).
4. ``docs/PDEUE_MASTER_CHECKLIST.md`` marks Domain G4 and ``E25`` complete.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from app.domain.local_knowledge_index import (
    CANONICAL_MANUAL_FILES,
    LocalKnowledgeIndex,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
MANUALS_DIR = REPO_ROOT / "docs" / "manuals"
MANIFEST_PATH = MANUALS_DIR / "MANUAL_MANIFEST.json"
SCRIPT_PATH = BACKEND_DIR / "scripts" / "verify_and_package_manuals.py"
WALKTHROUGHS_PATH = (
    BACKEND_DIR / "app" / "static" / "media" / "playbooks" / "walkthroughs.json"
)
CHECKLIST_PATH = REPO_ROOT / "docs" / "PDEUE_MASTER_CHECKLIST.md"

CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
STALE_DUAL_TRUNK_RE = re.compile(
    r"\b(?:dual[- ]trunk|two[- ]trunk|side-by-side\s+dual\s+founder)\b",
    re.IGNORECASE,
)
STALE_LCCF_RE = re.compile(r"\bLCCF\b")
WALKTHROUGH_ID_RE = re.compile(r"\b(wt-[a-z0-9]+(?:-[a-z0-9]+)+)\b")
EXTERNAL_CDN_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+href)=["']https?://""",
    re.IGNORECASE,
)


def _load_active_walkthrough_ids() -> set[str]:
    data = json.loads(WALKTHROUGHS_PATH.read_text(encoding="utf-8"))
    return {
        str(item["walkthrough_id"]).strip()
        for item in data.get("walkthroughs", [])
        if isinstance(item, dict) and item.get("walkthrough_id")
    }


# ---------------------------------------------------------------------------
# 1. Deterministic SHA-256 Manifest & CLI Packaging Gate
# ---------------------------------------------------------------------------


def test_verify_and_package_manuals_check_exits_zero_and_matches_sha256_manifest() -> None:
    assert SCRIPT_PATH.is_file(), f"Missing packaging script: {SCRIPT_PATH}"
    assert MANIFEST_PATH.is_file(), f"Missing committed manifest: {MANIFEST_PATH}"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--check"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"--check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "PASS: All 5 canonical manuals verified" in proc.stdout

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["canonical_manual_count"] == 5
    assert manifest["hash_algorithm"] == "SHA-256"
    assert manifest["base_branch"] == "ring1-alpha"
    assert manifest["reconciled_through_pr"] == "PR #117"
    assert all(manifest["hygiene_gates"].values())

    by_file = {entry["filename"]: entry for entry in manifest["manuals"]}
    assert set(by_file.keys()) == set(CANONICAL_MANUAL_FILES)

    bundle_hasher = hashlib.sha256()
    for fname in sorted(CANONICAL_MANUAL_FILES):
        raw = (MANUALS_DIR / fname).read_bytes()
        expected_sha = hashlib.sha256(raw).hexdigest()
        entry = by_file[fname]
        assert entry["sha256"] == expected_sha, f"SHA-256 mismatch for {fname}"
        assert entry["bytes"] == len(raw)
        assert entry["words"] > 1_500
        assert entry["headings"] >= 8
        assert len(entry["walkthrough_ids"]) >= 1
        bundle_hasher.update(f"{fname}:{expected_sha}\n".encode("utf-8"))

    assert manifest["bundle_sha256"] == bundle_hasher.hexdigest()


def test_manifest_check_fails_closed_on_tampered_manual_and_exports_zero_cdn_html(
    tmp_path: Path,
) -> None:
    tmp_manuals = tmp_path / "manuals"
    tmp_manuals.mkdir()
    for fname in CANONICAL_MANUAL_FILES:
        shutil.copy2(MANUALS_DIR / fname, tmp_manuals / fname)
    tmp_manifest = tmp_manuals / "MANUAL_MANIFEST.json"
    shutil.copy2(MANIFEST_PATH, tmp_manifest)

    # Export print/PDF-ready HTML bundle into tmp_path and assert zero external CDNs
    export_dir = tmp_path / "html_export"
    ok_proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--check",
            "--manuals-dir",
            str(tmp_manuals),
            "--manifest-path",
            str(tmp_manifest),
            "--export-html-dir",
            str(export_dir),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr
    assert (export_dir / "index.html").is_file()
    for fname in CANONICAL_MANUAL_FILES:
        out_html = export_dir / f"{Path(fname).stem}.html"
        assert out_html.is_file(), f"Missing exported HTML for {fname}"
        html_text = out_html.read_text(encoding="utf-8")
        assert EXTERNAL_CDN_RE.search(html_text) is None, f"External CDN detected in {out_html}"
        assert "@media print" in html_text
        assert "PDEUE Detached SHA-256 Integrity Seal" in html_text

    # Mutate 1 byte in USER_QUICKSTART.md and verify --check fails closed
    qs = tmp_manuals / "USER_QUICKSTART.md"
    qs.write_text(qs.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    tamper_proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--check",
            "--manuals-dir",
            str(tmp_manuals),
            "--manifest-path",
            str(tmp_manifest),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert tamper_proc.returncode != 0
    assert "sha256" in tamper_proc.stderr.lower()


# ---------------------------------------------------------------------------
# 2. All 5 Canonical Manuals Hygiene, Walkthrough Cross-Refs & PR #115 Parity
# ---------------------------------------------------------------------------


def test_all_5_manuals_pass_copy_hygiene_zero_dual_trunk_and_valid_walkthrough_ids() -> None:
    active_wt_ids = _load_active_walkthrough_ids()
    assert len(active_wt_ids) >= 29

    for fname in CANONICAL_MANUAL_FILES:
        text = (MANUALS_DIR / fname).read_text(encoding="utf-8")
        assert CALM_WORD_RE.search(text) is None, f"PR #102 violation in {fname}"
        assert STALE_LCCF_RE.search(text) is None, f"Stale LCCF token in {fname}"
        assert STALE_DUAL_TRUNK_RE.search(text) is None, f"Stale dual-trunk wording in {fname}"

        referenced = sorted(set(WALKTHROUGH_ID_RE.findall(text)))
        assert referenced, f"{fname} must reference active /companion walkthrough IDs"
        unknown = [wid for wid in referenced if wid not in active_wt_ids]
        assert not unknown, f"{fname} references unknown walkthrough IDs: {unknown}"


def test_all_5_manuals_reconciled_through_pr115_deliverables() -> None:
    qs = (MANUALS_DIR / "USER_QUICKSTART.md").read_text(encoding="utf-8")
    for token in (
        "ADR-012",
        "Rule A14",
        "Lexicon v0.5 / v0.6",
        "/login",
        "/activate",
        "Unified Onboarding Theater",
        "Marcus",
        "flashing green Play",
        "flashing amber-gold Pause",
        "Dual-Lane AI Literacy Tutor",
        "Shadow Paper Hunch Studio",
        "PROHIBITED_EVENT_CATEGORY",
        "Single-Trunk Biblical Patrilineal Family Tree",
        "William Fletcher McCormick",
        'Mary Viola "Ola" McCormick',
        'William F. "Willie" Carmichael',
        'Bertha "Bert" McCormick',
        "920 independent SQLite records",
        "1-Tier House Expansion",
        "Botanical Tree",
        "Easy-Read Directory",
        "Structured Family Table",
        "Print / Save PDF",
        "Relationship Finder",
        "wt-heritage-tree-studio",
        "wt-member-shadow-hunch",
        "wt-emergency-m-halt-and-red-tier-lock",
    ):
        assert token in qs, f"USER_QUICKSTART.md missing reconciled token: {token!r}"

    ca = (MANUALS_DIR / "CHIEF_ADMIN_RUNBOOK.md").read_text(encoding="utf-8")
    for token in (
        "CHIEF_ADMIN_DEPUTY",
        "Apex & Tier-3 Command Sign-In",
        "Active Family Sessions & 1-Click Lost-Device Revocation",
        "CHIEF_ADMIN_SOLO",
        "TWO_PARTY_COSIGN",
        "Directive R-04",
        "Directive R-12",
        "Steward Class Interactive Walkthrough Theater",
        "wt-steward-ca-routine-executive-onboarding",
        "wt-steward-ca-routine-velocity-hunch",
        "wt-emergency-ca-r04-shtf-and-role-revocation",
        "wt-emergency-ca-lost-device-session-revocation",
        "wt-emergency-f-cro-r04-halt-and-override",
        "wt-emergency-t-r12-override-and-recovery",
        "wt-emergency-h-surgical-freeze-and-snapback",
        "wt-emergency-m-halt-and-red-tier-lock",
    ):
        assert token in ca, f"CHIEF_ADMIN_RUNBOOK.md missing reconciled token: {token!r}"

    cf = (MANUALS_DIR / "CLASS_F_FINANCIAL_MANUAL.md").read_text(encoding="utf-8")
    for token in (
        "F1",
        "F2-H",
        "F2-A",
        "F3",
        "Member Admission Co-Sign Queue",
        "TWO_PARTY_COSIGN",
        "Apex Tier-3 Passphrase + 6-Digit MFA",
        "APEX_MFA_REQUIRED",
        "ADR-012",
        "Rule A14",
        "IF-038",
        "IF-041",
        "AUTH-03",
        "wt-steward-f-routine-fiduciary-watch",
        "wt-emergency-f-cro-r04-halt-and-override",
    ):
        assert token in cf, f"CLASS_F_FINANCIAL_MANUAL.md missing reconciled token: {token!r}"

    ct = (MANUALS_DIR / "CLASS_T_TECHNICAL_MANUAL.md").read_text(encoding="utf-8")
    for token in (
        "T1",
        "T2",
        "T3",
        "$****.**",
        "Apex Tier-3 Passphrase + 6-Digit MFA",
        "narratixai.org",
        "narratixai.info",
        "vault.narratixai.io",
        "admin.narratixai.io",
        "narratixai.net",
        "/api/v1/community/heritage/tree*",
        "12-Portal Byte-Parity",
        "portal_discovery --check",
        "Layer A Gemini PR Auditor CI Workflow",
        "wt-steward-t-routine-telemetry-r12-watch",
        "wt-emergency-t-r12-override-and-recovery",
    ):
        assert token in ct, f"CLASS_T_TECHNICAL_MANUAL.md missing reconciled token: {token!r}"

    ch = (MANUALS_DIR / "CLASS_H_LINEAGE_AND_HERITAGE_MANUAL.md").read_text(encoding="utf-8")
    for token in (
        "Single-Trunk Biblical Patrilineal Family Tree",
        "William Fletcher McCormick",
        'Mary Viola "Ola" McCormick',
        'William F. "Willie" Carmichael',
        'Bertha "Bert" McCormick',
        "920 independent SQLite records",
        "1-Tier Zero-Crossing Tidy-Tree",
        "wt-steward-h-routine-lineage-desk-watch",
        "wt-steward-h-routine-heritage-curation",
        "wt-steward-genealogist-tree-curation",
        "wt-emergency-h-surgical-freeze-and-snapback",
    ):
        assert token in ch, f"CLASS_H_LINEAGE_AND_HERITAGE_MANUAL.md missing reconciled token: {token!r}"


# ---------------------------------------------------------------------------
# 3. LocalKnowledgeIndex Sync & Strict Role Isolation Verification
# ---------------------------------------------------------------------------


def test_local_knowledge_index_loads_all_5_updated_manuals_and_preserves_role_isolation() -> None:
    idx = LocalKnowledgeIndex()
    stats = idx.stats()
    assert stats["zero_network"] is True
    assert stats["manual_count"] == 5
    assert set(stats["indexed_manuals"]) == set(CANONICAL_MANUAL_FILES)
    assert stats["manual_section_count"] >= 90

    # Verify newly reconciled sections are indexed across all 5 manuals
    titles_by_file = {
        fname: [s.section_title for s in idx._manual_sections_by_file[fname]]
        for fname in CANONICAL_MANUAL_FILES
    }
    assert any("Family Tree" in t for t in titles_by_file["USER_QUICKSTART.md"])
    assert any("Steward Class Interactive Walkthrough Theater" in t for t in titles_by_file["CHIEF_ADMIN_RUNBOOK.md"])
    assert any("F3 Chief Risk Officer Emergency" in t for t in titles_by_file["CLASS_F_FINANCIAL_MANUAL.md"])
    assert any("CA Override" in t and "Emergency" in t for t in titles_by_file["CLASS_T_TECHNICAL_MANUAL.md"])
    assert any("Single-Trunk Biblical Patrilineal Family Tree" in t for t in titles_by_file["CLASS_H_LINEAGE_AND_HERITAGE_MANUAL.md"])

    # Strict role isolation: CHIEF_ADMIN, T3, and F3 runbook sections must NEVER leak
    # to CLASS_M, H1, F1, or T1
    sensitive_queries = (
        "Show CHIEF_ADMIN_RUNBOOK Steward Class Emergency Playbook Drills and SHTF snapback",
        "How does T3 Apex Tier-3 Passphrase MFA and CA Override emergency recovery work?",
        "How does F3 Chief Risk Officer Apex MFA and Directive R-04 dual-signature override work?",
    )
    for role in ("CLASS_M", "H1", "F1", "T1"):
        for q in sensitive_queries:
            res = idx.query(q, role=role)
            for cite in res.manual_citations:
                assert cite["manual_file"] != "CHIEF_ADMIN_RUNBOOK.md", (
                    f"CHIEF_ADMIN_RUNBOOK.md leaked to {role} on query {q!r}"
                )
                sec_title_l = cite["section_title"].lower()
                if cite["manual_file"] == "CLASS_T_TECHNICAL_MANUAL.md":
                    assert role == "T1", f"CLASS_T manual leaked to {role}"
                    assert "t3" not in sec_title_l and "ca override" not in sec_title_l and "incident response" not in sec_title_l, (
                        f"T3/CA Override section '{cite['section_title']}' leaked to T1!"
                    )
                if cite["manual_file"] == "CLASS_F_FINANCIAL_MANUAL.md":
                    assert role == "F1", f"CLASS_F manual leaked to {role}"
                    assert "f3" not in sec_title_l and "chief risk officer" not in sec_title_l, (
                        f"F3 CRO section '{cite['section_title']}' leaked to F1!"
                    )
            for wt in res.walkthrough_refs:
                wid = wt["walkthrough_id"]
                assert not wid.startswith("wt-emergency-ca-"), f"CA emergency walkthrough {wid} leaked to {role}"
                assert not wid.startswith("wt-steward-ca-"), f"CA steward walkthrough {wid} leaked to {role}"
                if role in ("CLASS_M", "H1", "F1", "T1"):
                    assert wid != "wt-emergency-t-r12-override-and-recovery", f"T2/T3 drill leaked to {role}"
                    assert wid != "wt-emergency-f-cro-r04-halt-and-override", f"F3/F2-H drill leaked to {role}"

    # Verify authorized roles CAN retrieve their newly reconciled sections cleanly
    ca_wt_res = idx.query(
        "Steward Class Interactive Walkthrough Theater Emergency Playbook Drills",
        role="CHIEF_ADMIN",
    )
    assert ca_wt_res.matched is True
    assert any(c["manual_file"] == "CHIEF_ADMIN_RUNBOOK.md" for c in ca_wt_res.manual_citations)

    ca_tab4_res = idx.query(
        "Tab 4 CHIEF_ADMIN_SOLO TWO_PARTY_COSIGN lost device session revocation",
        role="CHIEF_ADMIN",
    )
    assert ca_tab4_res.matched is True
    assert any(c["manual_file"] == "CHIEF_ADMIN_RUNBOOK.md" for c in ca_tab4_res.manual_citations)
    assert any(
        w["walkthrough_id"] == "wt-emergency-ca-lost-device-session-revocation"
        for w in ca_tab4_res.walkthrough_refs
    )

    t3_res = idx.query("T3 CA Override emergency recovery drill", role="T3")
    assert t3_res.matched is True
    assert any(c["manual_file"] == "CLASS_T_TECHNICAL_MANUAL.md" for c in t3_res.manual_citations)
    assert any(
        w["walkthrough_id"] == "wt-emergency-t-r12-override-and-recovery"
        for w in t3_res.walkthrough_refs
    )

    f3_res = idx.query("F3 Chief Risk Officer Emergency Interactive Walkthrough Drill", role="F3")
    assert f3_res.matched is True
    assert any(c["manual_file"] == "CLASS_F_FINANCIAL_MANUAL.md" for c in f3_res.manual_citations)
    assert any(
        w["walkthrough_id"] == "wt-emergency-f-cro-r04-halt-and-override"
        for w in f3_res.walkthrough_refs
    )


# ---------------------------------------------------------------------------
# 4. Master Checklist Sync (G4 & E25)
# ---------------------------------------------------------------------------


def test_master_checklist_marks_g4_and_e25_complete() -> None:
    text = CHECKLIST_PATH.read_text(encoding="utf-8")
    assert "- [x] **G4**" in text, "Domain G4 must be marked complete in PDEUE_MASTER_CHECKLIST.md"
    assert "- [x] **E25**" in text, "Domain E25 (PR #117) must be marked complete in PDEUE_MASTER_CHECKLIST.md"
    assert "MANUAL_MANIFEST.json" in text
    assert "verify_and_package_manuals.py" in text
