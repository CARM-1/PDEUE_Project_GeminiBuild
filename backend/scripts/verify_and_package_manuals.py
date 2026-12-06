#!/usr/bin/env python3
"""Deterministic Role Manual Verification, Packaging & SHA-256 Integrity Manifest Utility.

Pure Python standard library (zero third-party runtime dependencies).

Capabilities:
- Computes deterministic SHA-256 hashes, byte/line/word/heading counts, and
  version metadata for all 5 canonical role manuals in ``docs/manuals/``.
- Enforces automated hygiene & parity gates on every run:
  1. PR #102 copy hygiene lock (ZERO ``\\bcalm(?:ly)?\\b`` matches).
  2. Zero raw living-member PII (SSNs, phone numbers, non-institutional personal
     emails, street addresses, raw bank routing/account numbers, or living-member
     names from ``family_tree_seed.json``).
  3. Zero stale ``\\bLCCF\\b`` tokens and zero stale pre-PR #111 dual-trunk tree
     references.
  4. Valid cross-references to active ``/companion`` walkthrough IDs in
     ``backend/app/static/media/playbooks/walkthroughs.json``.
- Writes or verifies ``docs/manuals/MANUAL_MANIFEST.json`` (``--write-manifest``
  / ``--check``).
- Optionally exports clean, self-contained, zero-CDN, print/PDF-ready HTML files
  for local distribution (``--export-html-dir <DIR>``) without committing binary
  ``.docx`` or ``.pdf`` blobs to Git.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import html
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANUALS_DIR = REPO_ROOT / "docs" / "manuals"
DEFAULT_MANIFEST_PATH = DEFAULT_MANUALS_DIR / "MANUAL_MANIFEST.json"
DEFAULT_WALKTHROUGHS_PATH = (
    REPO_ROOT / "backend" / "app" / "static" / "media" / "playbooks" / "walkthroughs.json"
)
DEFAULT_FAMILY_TREE_SEED_PATH = (
    REPO_ROOT / "backend" / "app" / "static" / "data" / "family_tree_seed.json"
)

MANIFEST_VERSION = "1.0.0"
RECONCILED_THROUGH_PR = "PR #117"
BASE_BRANCH = "ring1-alpha"
MIN_WORD_FLOOR = 1_500


@dataclass(frozen=True)
class CanonicalManualSpec:
    filename: str
    role_class: str
    college: str


CANONICAL_MANUAL_SPECS: Tuple[CanonicalManualSpec, ...] = (
    CanonicalManualSpec(
        filename="USER_QUICKSTART.md",
        role_class="CLASS_M",
        college="College of Foundations",
    ),
    CanonicalManualSpec(
        filename="CHIEF_ADMIN_RUNBOOK.md",
        role_class="CHIEF_ADMIN",
        college="Apex School of Sovereign Governance",
    ),
    CanonicalManualSpec(
        filename="CLASS_F_FINANCIAL_MANUAL.md",
        role_class="CLASS_F",
        college="School of Fiduciary Stewardship",
    ),
    CanonicalManualSpec(
        filename="CLASS_T_TECHNICAL_MANUAL.md",
        role_class="CLASS_T",
        college="Institute of Systems Engineering",
    ),
    CanonicalManualSpec(
        filename="CLASS_H_LINEAGE_AND_HERITAGE_MANUAL.md",
        role_class="CLASS_H",
        college="School of Sovereign Lineage & Heritage",
    ),
)

CALM_WORD_RE = re.compile(r"\bcalm(?:ly)?\b", re.IGNORECASE)
STALE_LCCF_RE = re.compile(r"\bLCCF\b")
STALE_DUAL_TRUNK_RE = re.compile(
    r"\b(?:dual[- ]trunk|two[- ]trunk|side-by-side\s+dual\s+founder)\b",
    re.IGNORECASE,
)
WORD_RE = re.compile(r"\b[\w$%-]+\b", re.UNICODE)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
H2_H3_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.MULTILINE)
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
WALKTHROUGH_ID_RE = re.compile(r"\b(wt-[a-z0-9]+(?:-[a-z0-9]+)+)\b")

# Raw PII detection patterns (strictly blocking real personal/banking PII)
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PHONE_RE = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b")
RAW_BANK_RE = re.compile(
    r"\b(?:(?:routing|aba|swift|iban)\s*(?:number|num|no\.?|#|code)?\s*[:=]\s*[A-Z0-9]{8,}"
    r"|account\s*(?:number|num|no\.?|#)\s*[:=]\s*\d{8,17})\b",
    re.IGNORECASE,
)
STREET_ADDRESS_RE = re.compile(
    r"\b\d{2,5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+"
    r"(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Ct|Court|Way|Pkwy)\b\.?"
)

SAFE_EMAIL_DOMAINS: Set[str] = {
    "narratixai.org",
    "narratixai.info",
    "narratixai.io",
    "narratixai.net",
    "narratix.io",
    "accounting.narratix.io",
    "vault.narratixai.io",
    "admin.narratixai.io",
    "example.com",
    "example.org",
}


def load_active_walkthrough_ids(walkthroughs_path: Path) -> Set[str]:
    if not walkthroughs_path.is_file():
        raise FileNotFoundError(f"Walkthrough catalog not found: {walkthroughs_path}")
    raw = json.loads(walkthroughs_path.read_text(encoding="utf-8"))
    ids: Set[str] = set()
    for entry in raw.get("walkthroughs", []):
        if isinstance(entry, dict):
            wid = str(entry.get("walkthrough_id") or "").strip()
            if wid:
                ids.add(wid)
    return ids


def load_living_member_patterns(seed_path: Path) -> List[Tuple[str, re.Pattern[str]]]:
    """Compile word-boundary matchers for living (non-deceased, gen >= 2) seed records."""
    if not seed_path.is_file():
        return []
    raw = json.loads(seed_path.read_text(encoding="utf-8"))
    people = raw.get("people", []) if isinstance(raw, dict) else []
    deceased_names = {
        str(p.get("full_name") or "").strip().lower()
        for p in people
        if isinstance(p, dict) and p.get("is_deceased") is True and p.get("full_name")
    }
    patterns: List[Tuple[str, re.Pattern[str]]] = []
    seen: Set[str] = set()
    for p in people:
        if not isinstance(p, dict):
            continue
        if p.get("is_deceased") is not False:
            continue
        gen = p.get("generation")
        if isinstance(gen, int) and gen < 2:
            # Generation 0-1 are founding/historical elders (e.g. P0006 Bertha "Bert" McCormick)
            continue
        full_name = str(p.get("full_name") or "").strip()
        lower_name = full_name.lower()
        if (
            len(full_name) < 8
            or len(full_name.split()) < 2
            or lower_name in deceased_names
            or lower_name in seen
        ):
            continue
        seen.add(lower_name)
        pid = str(p.get("person_id") or "LIVING")
        patterns.append((pid, re.compile(r"\b" + re.escape(full_name) + r"\b", re.IGNORECASE)))
    return patterns


def check_manual_hygiene(
    filename: str,
    text: str,
    *,
    active_walkthrough_ids: Set[str],
    living_member_patterns: Sequence[Tuple[str, re.Pattern[str]]],
) -> Tuple[List[str], List[str]]:
    """Validate one manual; returns (errors, sorted_walkthrough_ids)."""
    errors: List[str] = []

    words = WORD_RE.findall(text)
    if len(words) < MIN_WORD_FLOOR:
        errors.append(
            f"{filename}: word count {len(words)} is below publication floor ({MIN_WORD_FLOOR})"
        )

    for lineno, line in enumerate(text.splitlines(), start=1):
        if CALM_WORD_RE.search(line):
            errors.append(f"{filename}:{lineno}: PR #102 copy hygiene violation (disallowed 'calm/calmly')")
        if STALE_LCCF_RE.search(line):
            errors.append(f"{filename}:{lineno}: stale 'LCCF' reference found")
        if STALE_DUAL_TRUNK_RE.search(line):
            errors.append(f"{filename}:{lineno}: stale pre-PR #111 dual-trunk tree reference found")
        if SSN_RE.search(line):
            errors.append(f"{filename}:{lineno}: raw SSN-like PII pattern detected")
        if PHONE_RE.search(line):
            errors.append(f"{filename}:{lineno}: raw phone number PII pattern detected")
        if RAW_BANK_RE.search(line):
            errors.append(f"{filename}:{lineno}: raw banking routing/account credential detected (ADR-011)")
        if STREET_ADDRESS_RE.search(line):
            errors.append(f"{filename}:{lineno}: raw street address PII pattern detected")
        for m in EMAIL_RE.finditer(line):
            domain = m.group(1).lower()
            if domain not in SAFE_EMAIL_DOMAINS:
                errors.append(
                    f"{filename}:{lineno}: non-institutional personal email domain '{domain}' detected"
                )

    for pid, pat in living_member_patterns:
        if pat.search(text):
            errors.append(
                f"{filename}: living-member PII leak detected matching family tree record {pid}"
            )

    referenced_wts = sorted(set(WALKTHROUGH_ID_RE.findall(text)))
    if not referenced_wts:
        errors.append(f"{filename}: must reference at least one active /companion walkthrough ID")
    else:
        for wid in referenced_wts:
            if wid not in active_walkthrough_ids:
                errors.append(
                    f"{filename}: references unknown walkthrough ID '{wid}' not present in walkthroughs.json"
                )

    return errors, referenced_wts


def compute_manifest(
    *,
    manuals_dir: Path = DEFAULT_MANUALS_DIR,
    walkthroughs_path: Path = DEFAULT_WALKTHROUGHS_PATH,
    family_tree_seed_path: Path = DEFAULT_FAMILY_TREE_SEED_PATH,
) -> Tuple[Dict[str, Any], List[str]]:
    """Inspect all 5 canonical manuals and compute deterministic manifest + hygiene errors."""
    active_walkthrough_ids = load_active_walkthrough_ids(walkthroughs_path)
    living_member_patterns = load_living_member_patterns(family_tree_seed_path)

    errors: List[str] = []
    manual_entries: List[Dict[str, Any]] = []

    for spec in CANONICAL_MANUAL_SPECS:
        path = manuals_dir / spec.filename
        if not path.is_file():
            errors.append(f"Missing canonical manual: {path}")
            continue
        raw_bytes = path.read_bytes()
        text = raw_bytes.decode("utf-8")
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

        file_errors, referenced_wts = check_manual_hygiene(
            spec.filename,
            text,
            active_walkthrough_ids=active_walkthrough_ids,
            living_member_patterns=living_member_patterns,
        )
        errors.extend(file_errors)

        h1_match = H1_RE.search(text)
        title = h1_match.group(1).strip() if h1_match else spec.filename
        lines = text.splitlines()
        words = WORD_RE.findall(text)
        headings = HEADING_RE.findall(text)
        h2_h3 = H2_H3_RE.findall(text)

        manual_entries.append(
            {
                "filename": spec.filename,
                "relative_path": f"docs/manuals/{spec.filename}",
                "role_class": spec.role_class,
                "college": spec.college,
                "title": title,
                "sha256": sha256_hex,
                "bytes": len(raw_bytes),
                "lines": len(lines),
                "words": len(words),
                "headings": len(headings),
                "h2_h3_headings": len(h2_h3),
                "walkthrough_ids": referenced_wts,
            }
        )

    bundle_hasher = hashlib.sha256()
    for entry in sorted(manual_entries, key=lambda item: item["filename"]):
        bundle_hasher.update(f"{entry['filename']}:{entry['sha256']}\n".encode("utf-8"))

    manifest: Dict[str, Any] = {
        "manifest_version": MANIFEST_VERSION,
        "reconciled_through_pr": RECONCILED_THROUGH_PR,
        "base_branch": BASE_BRANCH,
        "hash_algorithm": "SHA-256",
        "canonical_manual_count": len(manual_entries),
        "bundle_sha256": bundle_hasher.hexdigest(),
        "hygiene_gates": {
            "zero_calm_wording": True,
            "zero_raw_living_pii": True,
            "zero_stale_lccf": True,
            "zero_stale_dual_trunk": True,
            "valid_walkthrough_cross_refs": True,
        },
        "manuals": manual_entries,
    }
    return manifest, errors


def verify_against_manifest(
    computed: Dict[str, Any],
    manifest_path: Path,
) -> List[str]:
    """Compare computed manifest against committed MANUAL_MANIFEST.json."""
    if not manifest_path.is_file():
        return [f"Committed manifest file not found: {manifest_path}"]
    try:
        committed = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON in {manifest_path}: {exc}"]

    diffs: List[str] = []
    for top_key in (
        "manifest_version",
        "reconciled_through_pr",
        "base_branch",
        "hash_algorithm",
        "canonical_manual_count",
        "bundle_sha256",
        "hygiene_gates",
    ):
        if committed.get(top_key) != computed.get(top_key):
            diffs.append(
                f"Manifest mismatch on '{top_key}': committed={committed.get(top_key)!r} "
                f"!= computed={computed.get(top_key)!r}"
            )

    committed_by_file = {
        str(item.get("filename")): item
        for item in (committed.get("manuals") or [])
        if isinstance(item, dict)
    }
    computed_by_file = {
        str(item.get("filename")): item
        for item in (computed.get("manuals") or [])
        if isinstance(item, dict)
    }

    if set(committed_by_file.keys()) != set(computed_by_file.keys()):
        diffs.append(
            f"Manual file set mismatch: committed={sorted(committed_by_file)} "
            f"!= computed={sorted(computed_by_file)}"
        )
    else:
        for fname in sorted(computed_by_file):
            c_item = committed_by_file[fname]
            live_item = computed_by_file[fname]
            for field_name in (
                "relative_path",
                "role_class",
                "college",
                "title",
                "sha256",
                "bytes",
                "lines",
                "words",
                "headings",
                "h2_h3_headings",
                "walkthrough_ids",
            ):
                if c_item.get(field_name) != live_item.get(field_name):
                    diffs.append(
                        f"{fname} mismatch on '{field_name}': "
                        f"committed={c_item.get(field_name)!r} != computed={live_item.get(field_name)!r}"
                    )

    return diffs


def _render_inline_md(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped


def _markdown_to_html_body(md_text: str) -> str:
    """Minimal pure-stdlib Markdown-to-HTML renderer for clean offline print/PDF export."""
    out: List[str] = []
    in_ul = False
    in_ol = False
    in_table = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _close_table() -> None:
        nonlocal in_table
        if in_table:
            out.append("</tbody></table>")
            in_table = False

    lines = md_text.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()

        if not stripped:
            _close_lists()
            _close_table()
            idx += 1
            continue

        if stripped == "---":
            _close_lists()
            _close_table()
            out.append("<hr>")
            idx += 1
            continue

        heading_m = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading_m:
            _close_lists()
            _close_table()
            lvl = len(heading_m.group(1))
            out.append(f"<h{lvl}>{_render_inline_md(heading_m.group(2).strip())}</h{lvl}>")
            idx += 1
            continue

        if stripped.startswith("|") and stripped.endswith("|"):
            _close_lists()
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if not in_table:
                out.append("<table><thead><tr>" + "".join(f"<th>{_render_inline_md(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                in_table = True
                # Skip separator row if present
                if idx + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[idx + 1].strip()):
                    idx += 1
            else:
                out.append("<tr>" + "".join(f"<td>{_render_inline_md(c)}</td>" for c in cells) + "</tr>")
            idx += 1
            continue

        _close_table()

        if stripped.startswith(">"):
            _close_lists()
            quote_text = stripped.lstrip(">").strip()
            out.append(f"<blockquote><p>{_render_inline_md(quote_text)}</p></blockquote>")
            idx += 1
            continue

        ul_m = re.match(r"^[-*]\s+(.+)$", stripped)
        if ul_m:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_render_inline_md(ul_m.group(1))}</li>")
            idx += 1
            continue

        ol_m = re.match(r"^\d+\.\s+(.+)$", stripped)
        if ol_m:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_render_inline_md(ol_m.group(1))}</li>")
            idx += 1
            continue

        _close_lists()
        out.append(f"<p>{_render_inline_md(stripped)}</p>")
        idx += 1

    _close_lists()
    _close_table()
    return "\n".join(out)


_PRINT_CSS = """
:root {
  --bg-canvas: #0B132B;
  --bg-card: #1C2541;
  --bg-surface: #1E293B;
  --border-subtle: #334155;
  --text-primary: #F8FAFC;
  --text-secondary: #CBD5E1;
  --text-muted: #94A3B8;
  --accent-sky: #38BDF8;
}
body {
  margin: 0;
  padding: 2rem;
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
  line-height: 1.55;
}
main {
  max-width: 960px;
  margin: 0 auto;
  background: var(--bg-card);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 2rem 2.5rem;
}
h1, h2, h3, h4 { color: var(--text-primary); }
h1 { font-size: 1.7rem; border-bottom: 2px solid var(--accent-sky); padding-bottom: 0.5rem; }
h2 { font-size: 1.25rem; margin-top: 1.75rem; border-bottom: 1px solid var(--border-subtle); padding-bottom: 0.3rem; }
code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  background: var(--bg-surface);
  color: var(--accent-sky);
  padding: 0.1rem 0.35rem;
  border-radius: 4px;
  font-size: 0.9em;
}
table { width: 100%; border-collapse: collapse; margin: 1rem 0; }
th, td { border: 1px solid var(--border-subtle); padding: 0.5rem 0.65rem; text-align: left; }
th { background: var(--bg-surface); color: var(--text-primary); }
blockquote {
  border-left: 4px solid var(--accent-sky);
  margin: 1rem 0;
  padding: 0.5rem 1rem;
  background: var(--bg-surface);
}
.integrity-footer {
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border-subtle);
  font-size: 0.85rem;
  color: var(--text-muted);
}
@media print {
  body { background: #FFFFFF; color: #0F172A; padding: 0; }
  main { background: #FFFFFF; border: none; padding: 0; max-width: 100%; }
  h1, h2, h3, h4, th { color: #0B132B; }
  th { background: #F1F5F9; }
  code { background: #F1F5F9; color: #0B132B; }
  blockquote { background: #F8FAFC; border-left-color: #0B132B; }
}
""".strip()


def export_html_bundle(
    manifest: Dict[str, Any],
    *,
    manuals_dir: Path,
    output_dir: Path,
) -> List[Path]:
    """Export zero-CDN print/PDF-ready HTML editions for all 5 canonical manuals plus index.html."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    index_rows: List[str] = []

    for entry in manifest.get("manuals", []):
        fname = entry["filename"]
        md_text = (manuals_dir / fname).read_text(encoding="utf-8")
        body_html = _markdown_to_html_body(md_text)
        out_name = f"{Path(fname).stem}.html"
        out_path = output_dir / out_name
        doc_html = (
            "<!DOCTYPE html>\n"
            "<html lang=\"en\">\n"
            "<head>\n"
            "  <meta charset=\"utf-8\">\n"
            f"  <title>{html.escape(entry['title'])}</title>\n"
            f"  <style>{_PRINT_CSS}</style>\n"
            "</head>\n"
            "<body>\n"
            "  <main>\n"
            f"{body_html}\n"
            "    <footer class=\"integrity-footer\">\n"
            f"      <strong>PDEUE Detached SHA-256 Integrity Seal ({html.escape(manifest['reconciled_through_pr'])}):</strong><br>\n"
            f"      File: <code>{html.escape(entry['relative_path'])}</code> · Role Class: <code>{html.escape(entry['role_class'])}</code><br>\n"
            f"      SHA-256: <code>{html.escape(entry['sha256'])}</code> · Words: {entry['words']} · Lines: {entry['lines']}\n"
            "    </footer>\n"
            "  </main>\n"
            "</body>\n"
            "</html>\n"
        )
        out_path.write_text(doc_html, encoding="utf-8")
        written.append(out_path)
        index_rows.append(
            "<tr>"
            f"<td><a href=\"{html.escape(out_name)}\" style=\"color:var(--accent-sky);\">{html.escape(entry['filename'])}</a></td>"
            f"<td><code>{html.escape(entry['role_class'])}</code></td>"
            f"<td>{entry['words']}</td>"
            f"<td><code>{html.escape(entry['sha256'])}</code></td>"
            "</tr>"
        )

    index_path = output_dir / "index.html"
    index_html = (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        "  <title>PDEUE Canonical Role Manuals — Print/PDF Package</title>\n"
        f"  <style>{_PRINT_CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        "  <main>\n"
        "    <h1>PDEUE Canonical Role Manuals — Local Print/PDF Package</h1>\n"
        f"    <p>Reconciled through <strong>{html.escape(manifest['reconciled_through_pr'])}</strong> on branch <code>{html.escape(manifest['base_branch'])}</code>. "
        f"Bundle SHA-256: <code>{html.escape(manifest['bundle_sha256'])}</code></p>\n"
        "    <table>\n"
        "      <thead><tr><th>Manual</th><th>Role Class</th><th>Words</th><th>SHA-256 Digest</th></tr></thead>\n"
        f"      <tbody>{''.join(index_rows)}</tbody>\n"
        "    </table>\n"
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )
    index_path.write_text(index_html, encoding="utf-8")
    written.append(index_path)
    return written


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify PDEUE canonical role manuals, write/check SHA-256 manifest, and optionally export print-ready HTML."
    )
    parser.add_argument(
        "--write-manifest",
        action="store_true",
        help="Run all hygiene gates and write deterministic docs/manuals/MANUAL_MANIFEST.json.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run all hygiene gates and verify exact SHA-256 & metadata parity against MANUAL_MANIFEST.json.",
    )
    parser.add_argument(
        "--export-html-dir",
        type=Path,
        default=None,
        help="Optional directory to write zero-CDN print/PDF-ready HTML editions of all 5 canonical manuals.",
    )
    parser.add_argument(
        "--manuals-dir",
        type=Path,
        default=DEFAULT_MANUALS_DIR,
        help="Override canonical manuals directory (default: docs/manuals).",
    )
    parser.add_argument(
        "--manifest-path",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Override manifest JSON path (default: docs/manuals/MANUAL_MANIFEST.json).",
    )
    parser.add_argument(
        "--walkthroughs-path",
        type=Path,
        default=DEFAULT_WALKTHROUGHS_PATH,
        help="Override walkthroughs.json path.",
    )
    parser.add_argument(
        "--family-tree-seed-path",
        type=Path,
        default=DEFAULT_FAMILY_TREE_SEED_PATH,
        help="Override family_tree_seed.json path for living-member PII verification.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.write_manifest and not args.check and args.export_html_dir is None:
        args.check = True

    manifest, hygiene_errors = compute_manifest(
        manuals_dir=args.manuals_dir,
        walkthroughs_path=args.walkthroughs_path,
        family_tree_seed_path=args.family_tree_seed_path,
    )
    if hygiene_errors:
        print("MANUAL VERIFICATION FAILED — hygiene/cross-reference errors:", file=sys.stderr)
        for err in hygiene_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.write_manifest:
        args.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(
            f"WROTE {args.manifest_path} ({manifest['canonical_manual_count']} manuals, "
            f"bundle_sha256={manifest['bundle_sha256']})"
        )

    if args.check:
        diffs = verify_against_manifest(manifest, args.manifest_path)
        if diffs:
            print("MANUAL MANIFEST CHECK FAILED:", file=sys.stderr)
            for diff in diffs:
                print(f"  - {diff}", file=sys.stderr)
            return 1
        print(
            f"PASS: All {manifest['canonical_manual_count']} canonical manuals verified "
            f"(bundle_sha256={manifest['bundle_sha256']}, 0 hygiene/PII/walkthrough errors)."
        )

    if args.export_html_dir is not None:
        written = export_html_bundle(
            manifest,
            manuals_dir=args.manuals_dir,
            output_dir=args.export_html_dir,
        )
        print(f"EXPORTED {len(written)} print/PDF-ready zero-CDN HTML files to {args.export_html_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
