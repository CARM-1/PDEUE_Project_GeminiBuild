#!/usr/bin/env python3
"""Deterministic, SIGPIPE-safe exit classifier for the Layer A Gemini PR Auditor.

Reads auditor outputs and `/tmp/gemini-client-error-*.json` logs directly via
Python file I/O (zero shell pipelines, zero `printf ... | grep -q` SIGPIPE risk
under `set -euo pipefail`) and classifies outcomes into:
  - Clean pass (`VERDICT: PASS`) -> exit 0
  - Missing `GEMINI_API_KEY` -> `::warning::` + exit 0
  - Transient upstream quota / rate-limit / unavailable errors
    (`HTTP 429`, `TerminalQuotaError`, `RetryableQuotaError`, `RESOURCE_EXHAUSTED`,
     `quota`, `rate limit`, `requests per day`, `HTTP 503`, `UNAVAILABLE`)
    -> `::warning::` + GitHub Step Summary + exit 0
  - Non-transient auth/config failures (`HTTP 401`, `HTTP 403`, `API_KEY_INVALID`,
    `UNAUTHENTICATED`, `PERMISSION_DENIED`) -> fail-closed `::error::` + exit 1
  - Substantive invariant violations (`VERDICT: ESCALATE`, `VERDICT: FAIL`,
    `VERDICT: RETRY`) -> fail-closed `::error::` + exit 1
  - Unknown/unexpected failures -> fail-closed `::error::` + exit 1
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import glob
import json
import os
from pathlib import Path
import re
import sys

DEFAULT_ERROR_GLOB = "/tmp/gemini-client-error-*.json"
MAX_ERROR_FILE_BYTES = 5 * 1024 * 1024  # 5 MiB safety cap per log file
_ERROR_REPORT_ALLOWED_KEYS = frozenset(
    {
        "error",
        "cause",
        "code",
        "status",
        "statuscode",
        "message",
        "name",
        "reason",
        "details",
        "type",
        "stack",
        "retrydelayms",
    }
)

# Non-transient auth/config patterns checked FIRST so invalid credentials never
# fail open even if a docs URL in the message mentions "quota".
_AUTH_CONFIG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("API_KEY_INVALID", re.compile(r"\bAPI_KEY_INVALID\b", re.IGNORECASE)),
    ("API key not valid", re.compile(r"API\s+key\s+not\s+valid", re.IGNORECASE)),
    ("invalid API key", re.compile(r"invalid\s+api[\s_-]*key", re.IGNORECASE)),
    ("UNAUTHENTICATED", re.compile(r"\bUNAUTHENTICATED\b", re.IGNORECASE)),
    ("PERMISSION_DENIED", re.compile(r"\bPERMISSION_DENIED\b", re.IGNORECASE)),
    (
        "HTTP 401/403",
        re.compile(r"\bHTTP(?:/[0-9.]+)?\s*(401|403)\b", re.IGNORECASE),
    ),
    (
        "status/code 401/403",
        re.compile(
            r"""["']?(?:code|status|statusCode)["']?\s*[:=]\s*(401|403)(?!\d)""",
            re.IGNORECASE,
        ),
    ),
    ("401 Unauthorized", re.compile(r"\b401\s+Unauthorized\b", re.IGNORECASE)),
    ("403 Forbidden", re.compile(r"\b403\s+Forbidden\b", re.IGNORECASE)),
    ("authentication failed", re.compile(r"authentication\s+failed", re.IGNORECASE)),
)

# Daily/terminal quota exhaustion: do NOT waste time retrying; skip gracefully.
_DAILY_QUOTA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TerminalQuotaError", re.compile(r"\bTerminalQuotaError\b", re.IGNORECASE)),
    (
        "exhausted daily quota",
        re.compile(r"exhausted\s+your\s+daily\s+quota", re.IGNORECASE),
    ),
    ("requests per day", re.compile(r"requests\s+per\s+day", re.IGNORECASE)),
    ("daily quota", re.compile(r"\bdaily\s+quota\b", re.IGNORECASE)),
    (
        "per-day limit exceeded",
        re.compile(r"per[\s-]+day\s+limit\s+exceeded", re.IGNORECASE),
    ),
    (
        "free_tier_requests daily metric",
        re.compile(r"generate_content_free_tier_requests", re.IGNORECASE),
    ),
)

# Per-minute / general rate-limit / 429 quota errors: eligible for a single
# short backoff retry before skipping gracefully.
_RATE_LIMIT_429_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("RetryableQuotaError", re.compile(r"\bRetryableQuotaError\b", re.IGNORECASE)),
    ("HTTP 429", re.compile(r"\bHTTP(?:/[0-9.]+)?\s*429\b", re.IGNORECASE)),
    (
        "status/code 429",
        re.compile(
            r"""["']?(?:code|status|statusCode)["']?\s*[:=]\s*429(?!\d)""",
            re.IGNORECASE,
        ),
    ),
    ("429", re.compile(r"(?<![:./\d])\b429\b(?![:.\d])")),
    ("RESOURCE_EXHAUSTED", re.compile(r"\bRESOURCE_EXHAUSTED\b", re.IGNORECASE)),
    ("Too Many Requests", re.compile(r"Too\s+Many\s+Requests", re.IGNORECASE)),
    ("rate limit", re.compile(r"\brate[\s-]+limit(?:ed|s)?\b", re.IGNORECASE)),
    ("quota", re.compile(r"\bquota\b", re.IGNORECASE)),
)

# Transient upstream 503 / service unavailable / high demand errors.
_UNAVAILABLE_503_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("HTTP 503", re.compile(r"\bHTTP(?:/[0-9.]+)?\s*503\b", re.IGNORECASE)),
    (
        "status/code 503",
        re.compile(
            r"""["']?(?:code|status|statusCode)["']?\s*[:=]\s*503(?!\d)""",
            re.IGNORECASE,
        ),
    ),
    ("503", re.compile(r"(?<![:./\d])\b503\b(?![:.\d])")),
    ("Service Unavailable", re.compile(r"Service\s+Unavailable", re.IGNORECASE)),
    ("UNAVAILABLE", re.compile(r"\bUNAVAILABLE\b", re.IGNORECASE)),
    (
        "experiencing high demand",
        re.compile(r"experiencing\s+high\s+demand", re.IGNORECASE),
    ),
    ("model overloaded", re.compile(r"model\s+is\s+overloaded", re.IGNORECASE)),
    (
        "temporarily unavailable",
        re.compile(r"temporarily\s+unavailable", re.IGNORECASE),
    ),
)

_LINE_VERDICT_RE = re.compile(
    r"(?im)^\s*(?:[>*#\-]+\s*)*(?:[`*_]+\s*)*VERDICT\s*:\s*(PASS|RETRY|ESCALATE|FAIL)\b"
)
_INLINE_VERDICT_RE = re.compile(r"(?i)\bVERDICT\s*:\s*(PASS|RETRY|ESCALATE|FAIL)\b")


@dataclass(frozen=True)
class ClassificationResult:
    exit_code: int
    status: str
    annotation: str
    summary_markdown: str
    should_retry: bool
    matched_reason: str


def _first_match(
    text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...]
) -> str | None:
    for label, pattern in patterns:
        if pattern.search(text):
            return label
    return None


def extract_final_verdict(summary_text: str) -> str | None:
    """Return the final auditor VERDICT token (PASS/RETRY/ESCALATE/FAIL), if any."""
    if not summary_text:
        return None
    line_matches = _LINE_VERDICT_RE.findall(summary_text)
    if line_matches:
        return line_matches[-1].upper()
    inline_matches = _INLINE_VERDICT_RE.findall(summary_text)
    if inline_matches:
        return inline_matches[-1].upper()
    return None


def _extract_error_text_from_payload(raw_text: str) -> str:
    """Extract only error fields from Gemini CLI JSON dumps, excluding session context.

    Gemini CLI `/tmp/gemini-client-error-*.json` files embed the full conversation
    `context` (including `GEMINI.md` and PR diffs that legitimately mention strings
    like `HTTP 403` or `API_KEY_INVALID`). Keeping only allowlisted error keys keeps
    classification focused strictly on the actual API/client error object.
    """
    stripped = raw_text.lstrip()
    if not stripped.startswith("{"):
        return raw_text
    try:
        parsed = json.loads(raw_text)
    except ValueError:
        return raw_text
    if not isinstance(parsed, dict):
        return raw_text
    pruned = {
        k: v
        for k, v in parsed.items()
        if k.lower() in _ERROR_REPORT_ALLOWED_KEYS
    }
    if pruned:
        return json.dumps(pruned, ensure_ascii=False)
    return raw_text


def collect_error_blob(
    *,
    error_text: str = "",
    summary_text: str = "",
    error_glob: str = DEFAULT_ERROR_GLOB,
    max_file_bytes: int = MAX_ERROR_FILE_BYTES,
) -> str:
    """Safely assemble error text and optional Gemini CLI temp error JSONs."""
    parts: list[str] = []
    if error_text:
        parts.append(error_text)
    if summary_text:
        parts.append(summary_text)
    if error_glob:
        for file_path in sorted(glob.glob(error_glob)):
            path = Path(file_path)
            if not path.is_file():
                continue
            try:
                with path.open("rb") as handle:
                    raw = handle.read(max_file_bytes)
                decoded = raw.decode("utf-8", errors="replace")
                parts.append(_extract_error_text_from_payload(decoded))
            except OSError:
                continue
    return "\n".join(parts)


def classify_auditor_result(
    *,
    api_key_present: bool = True,
    outcome: str = "failure",
    error_text: str = "",
    summary_text: str = "",
) -> ClassificationResult:
    """Classify the Layer A PR Auditor result with fail-closed security invariants."""
    if not api_key_present:
        return ClassificationResult(
            exit_code=0,
            status="SKIP_MISSING_KEY",
            annotation=(
                "::warning title=Gemini PR Auditor Skipped (Missing GEMINI_API_KEY)::"
                "GEMINI_API_KEY is empty (e.g., forked PR or secret not configured). "
                "Skipping Layer A Gemini PR Auditor gracefully."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Skipped (Missing `GEMINI_API_KEY`)\n\n"
                "`GEMINI_API_KEY` is not configured for this run (e.g., forked PR or unset secret). "
                "Check exited green with a warning.\n"
            ),
            should_retry=False,
            matched_reason="missing GEMINI_API_KEY",
        )

    normalized_outcome = (outcome or "failure").strip().lower()

    if normalized_outcome == "success":
        verdict = extract_final_verdict(summary_text)
        if verdict in {"ESCALATE", "FAIL", "RETRY"}:
            return ClassificationResult(
                exit_code=1,
                status="FAIL_INVARIANT_VERDICT",
                annotation=(
                    f"::error title=Gemini PR Auditor Verdict ({verdict})::"
                    f"Layer A PR Auditor returned VERDICT: {verdict}. "
                    "Failing PR check closed for remediation / Founder review."
                ),
                summary_markdown=(
                    f"### Layer A Gemini PR Auditor — Failed (`VERDICT: {verdict}`)\n\n"
                    f"The read-only invariant auditor returned **`VERDICT: {verdict}`**. "
                    "Check failed closed (`exit 1`). Review the posted PR audit comment.\n"
                ),
                should_retry=False,
                matched_reason=f"VERDICT: {verdict}",
            )
        if verdict == "PASS":
            return ClassificationResult(
                exit_code=0,
                status="PASS",
                annotation="",
                summary_markdown=(
                    "### Layer A Gemini PR Auditor — Passed (`VERDICT: PASS`)\n\n"
                    "Zero invariant violations detected.\n"
                ),
                should_retry=False,
                matched_reason="VERDICT: PASS",
            )
        if not summary_text or not summary_text.strip():
            return ClassificationResult(
                exit_code=0,
                status="PASS",
                annotation=(
                    "::warning title=Gemini PR Auditor Empty Response::"
                    "Gemini PR Auditor returned an empty response; skipping PR comment."
                ),
                summary_markdown=(
                    "### Layer A Gemini PR Auditor — Completed (Empty Response)\n\n"
                    "Auditor exited successfully with an empty response.\n"
                ),
                should_retry=False,
                matched_reason="empty success summary",
            )
        return ClassificationResult(
            exit_code=0,
            status="PASS",
            annotation=(
                "::warning title=Gemini PR Auditor Verdict Line Missing::"
                "Gemini PR Auditor completed without an explicit VERDICT line; review the PR comment."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Completed (No Explicit Verdict Line)\n\n"
                "Auditor exited successfully; review the posted PR audit comment.\n"
            ),
            should_retry=False,
            matched_reason="success without explicit verdict",
        )

    # Failure path: combine error_text and summary_text (NOTE: never run verdict
    # parsing on failure blobs because Gemini CLI error JSONs contain the prompt).
    blob = "\n".join(part for part in (error_text, summary_text) if part)

    # 1. Fail-closed on non-transient authentication / permission / API key errors.
    auth_match = _first_match(blob, _AUTH_CONFIG_PATTERNS)
    if auth_match is not None:
        return ClassificationResult(
            exit_code=1,
            status="FAIL_AUTH_OR_CONFIG",
            annotation=(
                "::error title=Gemini PR Auditor Failed (Auth/Config)::"
                f"Gemini PR Auditor failed with a non-transient auth/config error ({auth_match}). "
                "Failing closed."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Failed (Non-Transient Auth/Config Error)\n\n"
                f"Detected non-transient auth/config failure (`{auth_match}`). Check failed closed (`exit 1`).\n"
            ),
            should_retry=False,
            matched_reason=auth_match,
        )

    # 2. Transient daily / terminal quota exhaustion -> skip immediately (no retry).
    daily_match = _first_match(blob, _DAILY_QUOTA_PATTERNS)
    if daily_match is not None:
        return ClassificationResult(
            exit_code=0,
            status="SKIP_TRANSIENT_DAILY_QUOTA",
            annotation=(
                "::warning title=Gemini PR Auditor Skipped (Transient HTTP 429 Daily Quota)::"
                f"Upstream Gemini API returned a transient daily quota exhaustion error ({daily_match}). "
                "Skipping automated Layer A audit gracefully without failing the PR check."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Skipped (Transient Daily Quota / HTTP 429)\n\n"
                f"Upstream Gemini API returned a transient daily quota error (`{daily_match}`). "
                "Check exited green with a warning.\n"
            ),
            should_retry=False,
            matched_reason=daily_match,
        )

    # 3. Transient per-minute HTTP 429 / rate limit / quota -> eligible for 1 short retry.
    rate_limit_match = _first_match(blob, _RATE_LIMIT_429_PATTERNS)
    if rate_limit_match is not None:
        return ClassificationResult(
            exit_code=0,
            status="SKIP_TRANSIENT_RATE_LIMIT",
            annotation=(
                "::warning title=Gemini PR Auditor Skipped (Transient HTTP 429/Quota)::"
                f"Upstream Gemini API returned a transient HTTP 429 / quota / rate-limit error ({rate_limit_match}). "
                "Skipping automated Layer A audit gracefully without failing the PR check."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Skipped (Transient API 429 / Quota)\n\n"
                f"Upstream Gemini API returned a transient quota/rate-limit error (`{rate_limit_match}`). "
                "Check exited green with a warning.\n"
            ),
            should_retry=True,
            matched_reason=rate_limit_match,
        )

    # 4. Transient HTTP 503 / UNAVAILABLE / high demand -> skip gracefully.
    unavailable_match = _first_match(blob, _UNAVAILABLE_503_PATTERNS)
    if unavailable_match is not None:
        return ClassificationResult(
            exit_code=0,
            status="SKIP_TRANSIENT_UNAVAILABLE",
            annotation=(
                "::warning title=Gemini PR Auditor Skipped (Transient HTTP 503/Unavailable)::"
                f"Upstream Gemini API returned a transient HTTP 503 / unavailable error ({unavailable_match}). "
                "Skipping automated Layer A audit gracefully without failing the PR check."
            ),
            summary_markdown=(
                "### Layer A Gemini PR Auditor — Skipped (Transient API 503 / Unavailable)\n\n"
                f"Upstream Gemini API returned a transient service-unavailable error (`{unavailable_match}`). "
                "Check exited green with a warning.\n"
            ),
            should_retry=False,
            matched_reason=unavailable_match,
        )

    # 5. Default fail-closed on any unexpected/unknown crash or non-transient error.
    return ClassificationResult(
        exit_code=1,
        status="FAIL_NON_TRANSIENT",
        annotation=(
            "::error title=Gemini PR Auditor Failed::"
            "Gemini PR Auditor failed with a non-transient error."
        ),
        summary_markdown=(
            "### Layer A Gemini PR Auditor — Failed (Non-Transient Error)\n\n"
            "Gemini PR Auditor exited with an unclassified non-transient failure. Check failed closed (`exit 1`).\n"
        ),
        should_retry=False,
        matched_reason="unclassified non-transient error",
    )


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "y", "on"}:
        return True
    if lowered in {"0", "false", "no", "n", "off", ""}:
        return False
    return default


def _read_optional_file(path_str: str | None) -> str:
    if not path_str:
        return ""
    path = Path(path_str)
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        raw = handle.read(MAX_ERROR_FILE_BYTES)
    return raw.decode("utf-8", errors="replace")


def _append_file(path_str: str | None, content: str) -> None:
    if not path_str or not content:
        return
    with Path(path_str).open("a", encoding="utf-8") as handle:
        handle.write(content)
        if not content.endswith("\n"):
            handle.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Classify Layer A Gemini PR Auditor outputs without shell pipes."
    )
    parser.add_argument(
        "--mode",
        choices=("classify", "retry-check"),
        default="classify",
        help="Run final exit classification or pre-retry per-minute 429 check.",
    )
    parser.add_argument(
        "--api-key-present",
        default=None,
        help="Whether GEMINI_API_KEY is present ('true' or 'false').",
    )
    parser.add_argument(
        "--outcome",
        default="failure",
        choices=("success", "failure", "skipped"),
        help="Outcome of the Gemini PR Auditor step.",
    )
    parser.add_argument("--error-text", default=None, help="Inline error text.")
    parser.add_argument("--error-file", default=None, help="Path to error log file.")
    parser.add_argument("--summary-text", default=None, help="Inline summary text.")
    parser.add_argument(
        "--summary-file", default=None, help="Path to summary/comment file."
    )
    parser.add_argument(
        "--error-glob",
        default=DEFAULT_ERROR_GLOB,
        help="Glob pattern for Gemini CLI temp error JSON files (empty to disable).",
    )
    parser.add_argument(
        "--step-summary-file",
        default=None,
        help="Path to GITHUB_STEP_SUMMARY (defaults to env GITHUB_STEP_SUMMARY).",
    )
    parser.add_argument(
        "--github-output",
        default=None,
        help="Path to GITHUB_OUTPUT (defaults to env GITHUB_OUTPUT for retry-check).",
    )
    args = parser.parse_args(argv)

    api_key_raw = (
        args.api_key_present
        if args.api_key_present is not None
        else os.environ.get("GEMINI_API_KEY_PRESENT")
    )
    api_key_present = _parse_bool(api_key_raw, default=True)

    # Resolve error & summary sources from CLI args, files, and workflow env vars.
    retry_outcome = os.environ.get("RETRY_OUTCOME", "").strip().lower()
    if args.error_text is not None:
        env_error = args.error_text
    elif retry_outcome == "failure":
        retry_err = os.environ.get("RETRY_AUDIT_ERROR", "")
        primary_err = os.environ.get("AUDIT_ERROR", "")
        env_error = retry_err if retry_err.strip() else primary_err
    else:
        env_error = os.environ.get("AUDIT_ERROR", "")

    if args.summary_text is not None:
        env_summary = args.summary_text
    elif retry_outcome == "failure":
        retry_sum = os.environ.get("RETRY_AUDIT_SUMMARY", "")
        primary_sum = os.environ.get("AUDIT_SUMMARY", "")
        env_summary = retry_sum if retry_sum.strip() else primary_sum
    else:
        env_summary = os.environ.get("AUDIT_SUMMARY", "")

    file_error = _extract_error_text_from_payload(_read_optional_file(args.error_file))
    file_summary = _read_optional_file(args.summary_file)

    combined_summary = "\n".join(p for p in (env_summary, file_summary) if p)
    combined_error = collect_error_blob(
        error_text="\n".join(p for p in (env_error, file_error) if p),
        summary_text="",
        error_glob=args.error_glob if args.outcome != "success" else "",
    )

    result = classify_auditor_result(
        api_key_present=api_key_present,
        outcome=args.outcome,
        error_text=combined_error,
        summary_text=combined_summary,
    )

    if args.mode == "retry-check":
        gh_output = (
            args.github_output
            if args.github_output is not None
            else os.environ.get("GITHUB_OUTPUT", "")
        )
        should_retry_str = "true" if result.should_retry else "false"
        output_lines = (
            f"should_retry={should_retry_str}\n"
            f"classification={result.status}\n"
        )
        if gh_output:
            _append_file(gh_output, output_lines)
        else:
            sys.stdout.write(output_lines)
        if result.should_retry:
            print(
                "::notice title=Gemini PR Auditor Retry (Per-Minute HTTP 429)::"
                f"Detected transient per-minute rate limit ({result.matched_reason}); "
                "sleeping briefly before one bounded retry."
            )
        return 0

    if result.annotation:
        print(result.annotation)

    step_summary_path = (
        args.step_summary_file
        if args.step_summary_file is not None
        else os.environ.get("GITHUB_STEP_SUMMARY", "")
    )
    if step_summary_path and result.summary_markdown:
        _append_file(step_summary_path, result.summary_markdown)

    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
