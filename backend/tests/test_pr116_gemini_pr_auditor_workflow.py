"""PR #116 regression tests for Layer A Gemini PR Auditor workflow & SIGPIPE-safe classifier (E24)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "gemini-pr-auditor.yml"
CLASSIFIER_PATH = REPO_ROOT / ".github" / "scripts" / "classify_pr_auditor_result.py"


def _load_workflow() -> tuple[str, dict]:
    assert WORKFLOW_PATH.is_file(), f"Missing workflow file: {WORKFLOW_PATH}"
    raw = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw)
    assert isinstance(parsed, dict), "Workflow YAML must parse into a mapping"
    return raw, parsed


def _run_classifier(
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    summary_file: Path | None = None,
    github_output: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
    }
    if summary_file is not None:
        env["GITHUB_STEP_SUMMARY"] = str(summary_file)
    if github_output is not None:
        env["GITHUB_OUTPUT"] = str(github_output)
    if env_overrides:
        env.update(env_overrides)

    return subprocess.run(
        [sys.executable, str(CLASSIFIER_PATH), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_pr116_workflow_yaml_preserves_readonly_sandbox_and_eliminates_sigpipe_patterns():
    raw, workflow = _load_workflow()
    assert CLASSIFIER_PATH.is_file(), f"Missing classifier helper script: {CLASSIFIER_PATH}"

    # 1. Trigger strictly on pull_request targeting ring1-alpha only.
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers.keys()) == {"pull_request"}
    assert triggers["pull_request"]["branches"] == ["ring1-alpha"]

    # 2. Least-privilege permissions preserved.
    assert workflow.get("permissions") == {
        "contents": "read",
        "pull-requests": "write",
        "issues": "write",
    }

    # 3. Zero unsafe `printf ... | grep -q` or `printf ... |` SIGPIPE patterns under pipefail.
    assert not re.search(r"printf\b[^\n|]*\|\s*grep\b[^\n]*-[a-zA-Z]*q", raw), (
        "Workflow must not pipe printf into grep -q (triggers SIGPIPE / Broken pipe under pipefail)"
    )
    assert not re.search(r"printf\b[^\n|]*\|", raw), (
        "Workflow must not pipe printf into downstream commands under pipefail"
    )

    # 4. Every LLM step preserves strict read-only sandbox & model fallback invariants.
    job = next(iter(workflow["jobs"].values()))
    steps = job["steps"]
    llm_steps = [
        s for s in steps if s.get("uses") == "google-github-actions/run-gemini-cli@v0"
    ]
    assert len(llm_steps) == 2, (
        "Expected primary LLM audit step plus single bounded per-minute 429 retry step"
    )
    for step in llm_steps:
        assert step.get("env", {}).get("GITHUB_TOKEN") == "", (
            f"Step {step.get('id')} must scrub GITHUB_TOKEN to empty string"
        )
        assert step.get("continue-on-error") is True
        with_cfg = step.get("with", {})
        model_expr = str(with_cfg.get("gemini_model", ""))
        assert "vars.GEMINI_MODEL" in model_expr
        assert "flash" in model_expr.lower()

        settings = json.loads(str(with_cfg.get("settings", "{}")))
        excluded_tools = set(settings.get("tools", {}).get("exclude", []))
        assert {"write_file", "replace"}.issubset(excluded_tools), (
            f"Step {step.get('id')} must exclude write_file and replace tools"
        )
        max_turns = int(settings.get("model", {}).get("maxSessionTurns", 0))
        assert 1 <= max_turns <= 25, f"maxSessionTurns must remain bounded; got {max_turns}"

    # 5. Bounded 15s backoff retry runs strictly conditionally on per-minute 429.
    decide_step = next(s for s in steps if s.get("id") == "decide_retry")
    assert "sleep 15" in str(decide_step.get("run", ""))
    retry_step = next(s for s in steps if s.get("id") == "gemini_auditor_retry")
    assert "steps.decide_retry.outputs.should_retry == 'true'" in str(retry_step.get("if", ""))

    # 6. Read-only guarantee: workflow never pushes commits or merges PRs.
    assert "git push" not in raw
    assert "gh pr merge" not in raw


def test_pr116_case1_clean_verdict_pass_exits_zero(tmp_path: Path):
    summary_file = tmp_path / "step_summary.md"
    comment_file = tmp_path / "audit_comment.md"
    comment_file.write_text(
        "## PDEUE Layer A Autonomous PR Audit\n\n"
        "- ADR-008 exact-cent integer accounting: PASS\n"
        "- ADR-011 zero banking credentials: PASS\n"
        "- Protected boundaries untouched: PASS\n\n"
        "VERDICT: PASS\n",
        encoding="utf-8",
    )

    proc = _run_classifier(
        [
            "--mode",
            "classify",
            "--outcome",
            "success",
            "--summary-file",
            str(comment_file),
            "--error-glob",
            "",
        ],
        summary_file=summary_file,
    )
    assert proc.returncode == 0, f"Expected exit 0 for VERDICT: PASS; got {proc.returncode}: {proc.stdout} {proc.stderr}"
    assert "::error" not in proc.stdout
    assert "VERDICT: PASS" in summary_file.read_text(encoding="utf-8")


def test_pr116_case2_large_150kb_terminal_quota_429_zero_broken_pipe(tmp_path: Path):
    """Prove >100 KB TerminalQuotaError / HTTP 429 / requests-per-day payload exits 0 with zero Broken pipe."""
    summary_file = tmp_path / "step_summary.md"
    gh_output = tmp_path / "github_output.txt"
    huge_error_json = tmp_path / "gemini-client-error-Turn.run-sendMessageStream-test.json"

    # Build a >150 KB realistic Gemini CLI error report that ALSO contains the
    # auditor prompt (`VERDICT: ESCALATE`), `GEMINI.md` (`HTTP 403`), and PR diff
    # text mentioning `HTTP 401` / `API_KEY_INVALID` inside session `context` —
    # reproducing the exact structure of `/tmp/gemini-client-error-*.json`.
    large_payload = {
        "error": {
            "name": "TerminalQuotaError",
            "status": 429,
            "message": (
                "TerminalQuotaError: You have exhausted your daily quota on this model. "
                "HTTP 429 RESOURCE_EXHAUSTED: Generate content requests per day limit exceeded on Free Tier."
            ),
        },
        "context": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Final verdict must match VERDICT: PASS, VERDICT: RETRY, or VERDICT: ESCALATE. "
                            "GEMINI.md excerpt: enforce server-side HTTP 403 isolation. "
                            "PR diff excerpt: HTTP 401 API_KEY_INVALID PERMISSION_DENIED. "
                            + ("A" * 160_000)
                        )
                    }
                ],
            }
        ],
    }
    huge_error_json.write_text(json.dumps(large_payload), encoding="utf-8")
    assert huge_error_json.stat().st_size > 150_000

    # First: retry-check must NOT waste 15s retrying a daily TerminalQuotaError.
    retry_proc = _run_classifier(
        [
            "--mode",
            "retry-check",
            "--outcome",
            "failure",
            "--error-glob",
            str(tmp_path / "gemini-client-error-*.json"),
        ],
        github_output=gh_output,
    )
    assert retry_proc.returncode == 0
    assert "Broken pipe" not in retry_proc.stderr
    assert "should_retry=false" in gh_output.read_text(encoding="utf-8")

    # Second: final classification emits ::warning + step summary + exit 0 with zero Broken pipe.
    proc = _run_classifier(
        [
            "--mode",
            "classify",
            "--outcome",
            "failure",
            "--error-file",
            str(huge_error_json),
            "--error-glob",
            "",
        ],
        summary_file=summary_file,
    )
    assert proc.returncode == 0, f"Large 429 daily quota log must exit 0; got {proc.returncode}: {proc.stdout} {proc.stderr}"
    assert "Broken pipe" not in proc.stderr
    assert "::warning" in proc.stdout
    assert "::error" not in proc.stdout
    assert "429" in summary_file.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "payload",
    [
        "HTTP 429 Too Many Requests: rate limit reached for this minute",
        "RetryableQuotaError: RESOURCE_EXHAUSTED (code: 429)",
        "Error 429: quota exceeded — please retry shortly",
    ],
)
def test_pr116_per_minute_429_requests_single_retry_then_gracefully_skips(
    tmp_path: Path, payload: str
):
    gh_output = tmp_path / "github_output.txt"
    summary_file = tmp_path / "step_summary.md"

    retry_proc = _run_classifier(
        ["--mode", "retry-check", "--outcome", "failure", "--error-glob", ""],
        env_overrides={"AUDIT_ERROR": payload},
        github_output=gh_output,
    )
    assert retry_proc.returncode == 0
    assert "should_retry=true" in gh_output.read_text(encoding="utf-8")

    classify_proc = _run_classifier(
        ["--mode", "classify", "--outcome", "failure", "--error-glob", ""],
        env_overrides={"AUDIT_ERROR": payload},
        summary_file=summary_file,
    )
    assert classify_proc.returncode == 0
    assert "::warning" in classify_proc.stdout
    assert "::error" not in classify_proc.stdout


@pytest.mark.parametrize(
    "payload",
    [
        "HTTP 503 Service Unavailable: upstream overloaded",
        '{"error":{"status":"UNAVAILABLE","code":503,"message":"This model is currently experiencing high demand."}}',
    ],
)
def test_pr116_case3_transient_http_503_unavailable_warns_and_exits_zero(
    tmp_path: Path, payload: str
):
    summary_file = tmp_path / "step_summary.md"
    proc = _run_classifier(
        ["--mode", "classify", "--outcome", "failure", "--error-glob", ""],
        env_overrides={"AUDIT_ERROR": payload},
        summary_file=summary_file,
    )
    assert proc.returncode == 0, f"Transient 503/UNAVAILABLE must exit 0: {proc.stdout} {proc.stderr}"
    assert "::warning" in proc.stdout
    assert "::error" not in proc.stdout
    assert "503" in summary_file.read_text(encoding="utf-8")


def test_pr116_case4_missing_gemini_api_key_warns_and_exits_zero(tmp_path: Path):
    summary_file = tmp_path / "step_summary.md"
    proc = _run_classifier(
        [
            "--mode",
            "classify",
            "--api-key-present",
            "false",
            "--outcome",
            "skipped",
            "--error-glob",
            "",
        ],
        summary_file=summary_file,
    )
    assert proc.returncode == 0
    assert "::warning" in proc.stdout
    assert "GEMINI_API_KEY" in proc.stdout
    assert "GEMINI_API_KEY" in summary_file.read_text(encoding="utf-8")

    # Also verify the actual check_secret step in the YAML workflow emits ::warning + enabled=false + exit 0.
    _, workflow = _load_workflow()
    steps = next(iter(workflow["jobs"].values()))["steps"]
    check_step = next(s for s in steps if s.get("id") == "check_secret")
    gh_output = tmp_path / "check_secret_out.txt"
    step_summary = tmp_path / "check_secret_summary.md"
    step_proc = subprocess.run(
        ["bash", "-c", str(check_step["run"])],
        env={
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GEMINI_API_KEY": "",
            "GITHUB_OUTPUT": str(gh_output),
            "GITHUB_STEP_SUMMARY": str(step_summary),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert step_proc.returncode == 0
    assert "::warning" in step_proc.stdout
    assert "enabled=false" in gh_output.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" in step_summary.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "payload",
    [
        '{"error":{"code":401,"status":"UNAUTHENTICATED","message":"API_KEY_INVALID: API key not valid."}}',
        "HTTP 401 Unauthorized: invalid api key (see docs/quota-and-keys)",
        "HTTP 403 PERMISSION_DENIED: caller does not have permission",
        "SyntaxError: unexpected token in runner wrapper script",
    ],
)
def test_pr116_case5_nontransient_auth_and_config_errors_fail_closed(
    tmp_path: Path, payload: str
):
    summary_file = tmp_path / "step_summary.md"
    gh_output = tmp_path / "github_output.txt"

    retry_proc = _run_classifier(
        ["--mode", "retry-check", "--outcome", "failure", "--error-glob", ""],
        env_overrides={"AUDIT_ERROR": payload},
        github_output=gh_output,
    )
    assert retry_proc.returncode == 0
    assert "should_retry=false" in gh_output.read_text(encoding="utf-8")

    proc = _run_classifier(
        ["--mode", "classify", "--outcome", "failure", "--error-glob", ""],
        env_overrides={"AUDIT_ERROR": payload},
        summary_file=summary_file,
    )
    assert proc.returncode == 1, f"Non-transient error must fail closed (exit 1): {proc.stdout}"
    assert "::error" in proc.stdout
    assert "::warning" not in proc.stdout


@pytest.mark.parametrize("verdict", ["ESCALATE", "FAIL", "RETRY"])
def test_pr116_case6_substantive_invariant_violation_verdict_fails_closed(
    tmp_path: Path, verdict: str
):
    summary_file = tmp_path / "step_summary.md"
    comment_file = tmp_path / "audit_comment.md"
    comment_file.write_text(
        "## PDEUE Layer A Autonomous PR Audit\n\n"
        "- Protected boundary violation detected: Gate G1 default weakened.\n\n"
        f"VERDICT: {verdict}\n",
        encoding="utf-8",
    )

    proc = _run_classifier(
        [
            "--mode",
            "classify",
            "--outcome",
            "success",
            "--summary-file",
            str(comment_file),
            "--error-glob",
            "",
        ],
        summary_file=summary_file,
    )
    assert proc.returncode == 1, f"VERDICT: {verdict} must fail closed (exit 1): {proc.stdout}"
    assert "::error" in proc.stdout
    assert verdict in proc.stdout
    assert f"VERDICT: {verdict}" in summary_file.read_text(encoding="utf-8")


def test_pr116_workflow_handle_auditor_error_step_handles_large_payload_via_bash(
    tmp_path: Path,
):
    """Execute the exact bash script from handle_auditor_error with a >100 KB AUDIT_ERROR-sized error."""
    _, workflow = _load_workflow()
    steps = next(iter(workflow["jobs"].values()))["steps"]
    error_step = next(s for s in steps if s.get("id") == "handle_auditor_error")
    script = str(error_step["run"])

    summary_file = tmp_path / "step_summary.md"
    # Pass a ~90 KB AUDIT_ERROR (safe under Linux 128 KB single-env-var limit,
    # well above the 64 KB Linux pipe buffer that triggered SIGPIPE previously).
    large_429_env = (
        "TerminalQuotaError: You have exhausted your daily quota on this model.\n"
        "Generate content requests per day limit exceeded on Free Tier.\n"
        + ("X" * 90_000)
    )
    proc = subprocess.run(
        ["bash", "-c", script],
        cwd=str(REPO_ROOT / "backend"),
        env={
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GITHUB_STEP_SUMMARY": str(summary_file),
            "AUDIT_ERROR": large_429_env,
            "AUDIT_SUMMARY": "",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"Workflow step must exit 0 on >64KB 429 blob: {proc.stdout} {proc.stderr}"
    assert "Broken pipe" not in proc.stderr
    assert "::warning" in proc.stdout
