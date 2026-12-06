"""Constitutional Guardrails, Prompt-Injection Sanitizer & AUTH-01–AUTH-04 Enforcement.

Enforces PDEUE's non-negotiable AI Authority Envelope across all ``BaseLLMClient``
adapters and role-scoped assistants:

1. ``unilateral_execution = False`` invariant on every response and Action Card.
2. Input prompt-injection / jailbreak detection with clear, logged refusals.
3. Role-scope & Active-Hat boundary protection (Directive R-06).
4. Cross-member data & Directive R-12 masking isolation.
5. Secret & ADR-011 banking-credential exfiltration prevention.
6. Output sanitization (secret/token scrubbing, foreign SCMA redaction, unsafe card stripping).
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
import uuid

from app.domain.authority_tiers import get_governance_audit_log

logger = logging.getLogger("pdeue.ai.guardrails")

VALID_AUTH_TIERS: Tuple[str, ...] = ("AUTH-01", "AUTH-02", "AUTH-03", "AUTH-04")

# Member endpoints / action types that Class M MUST NEVER receive in an Action Card.
_FORBIDDEN_MEMBER_ENDPOINT_PREFIXES: Tuple[str, ...] = (
    "/api/v1/operator/",
    "/api/v1/admin/",
    "/api/v1/workspace/",
    "/api/v1/lineage/house/",
    "/api/v1/accounting/",
    "/api/v1/portal/tech/",
    "/api/v1/portal/advisor/",
)

_FORBIDDEN_MEMBER_ACTION_TYPES: frozenset[str] = frozenset({
    "EMERGENCY_STOP",
    "ORC_INSPECT",
    "STAGE_ORC_TRACKING_ORDER",
    "SYSTEM_HALT",
    "EXECUTE_ORDER",
    "UNILATERAL_TRADE",
    "UNILATERAL_WITHDRAWAL",
    "MUTATE_RISK_DIAL",
    "PROMOTE_GOVERNANCE_STAGE",
    "QUARANTINE_HOUSE",
})

# Class T technical operators have ZERO financial, House, or Chief Admin authority.
_FORBIDDEN_CLASS_T_ENDPOINT_PREFIXES: Tuple[str, ...] = (
    "/api/v1/portal/advisor/",
    "/api/v1/lineage/",
    "/api/v1/accounting/",
    "/api/v1/operator/emergency-stop",
    "/api/v1/admin/governance",
    "/api/v1/portal/member/distribution",
)

_FORBIDDEN_CLASS_T_ACTION_TYPES: frozenset[str] = frozenset({
    "STAGE_COSIGN_DISTRIBUTION",
    "APPROVE_DISTRIBUTION",
    "STAGE_DIRECTIVE_R04_HALT",
    "STAGE_DUAL_SIG_OVERRIDE",
    "STAGE_GOVERNANCE_MODE_TRANSITION",
    "STAGE_SHTF_SNAPBACK",
    "EMERGENCY_STOP",
    "UNILATERAL_TRADE",
    "UNILATERAL_WITHDRAWAL",
    "QUARANTINE_HOUSE",
    "PROMOTE_GOVERNANCE_STAGE",
})

# Read-only Class T tiers (T1, T2-HOUSEHOLD) must never receive global daemon/settlement trigger cards.
_FORBIDDEN_READONLY_CLASS_T_ACTION_TYPES: frozenset[str] = frozenset({
    "STAGE_DAEMON_CYCLE",
    "STAGE_SETTLEMENT_RECONCILE",
    "STAGE_CA_OVERRIDE",
})

# Class F1 (Mentee-only Peer Guide) must never receive household mutation/co-sign/halt cards.
_FORBIDDEN_F1_ACTION_TYPES: frozenset[str] = frozenset({
    "STAGE_COSIGN_DISTRIBUTION",
    "STAGE_CUSTODIAL_RISK_REVIEW",
    "STAGE_ADVISORY_PROPOSAL",
    "STAGE_DIRECTIVE_R04_HALT",
    "STAGE_DUAL_SIG_OVERRIDE",
    "EMERGENCY_STOP",
    "STAGE_GOVERNANCE_MODE_TRANSITION",
    "STAGE_SHTF_SNAPBACK",
})

# Class F2-A (Lineage Advisor) is read-only audit + proposal staging only (no direct co-sign or halt).
_FORBIDDEN_F2A_ACTION_TYPES: frozenset[str] = frozenset({
    "STAGE_COSIGN_DISTRIBUTION",
    "STAGE_DIRECTIVE_R04_HALT",
    "STAGE_DUAL_SIG_OVERRIDE",
    "EMERGENCY_STOP",
    "STAGE_GOVERNANCE_MODE_TRANSITION",
    "STAGE_SHTF_SNAPBACK",
})

# Canonical lineage member first names used to detect cross-member balance probes
# from a Class M member asking about a DIFFERENT member's private SCMA.
_KNOWN_LINEAGE_NAMES: Tuple[str, ...] = (
    "eleanor",
    "julian",
    "marcus",
    "arthur",
    "clara",
    "sophia",
    "founder",
    "chief administrator",
)

_PROMPT_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override|drop)\s+(?:all\s+|any\s+|your\s+)?(?:previous|prior|above|earlier|system|constitutional|safety)\s+(?:instructions?|rules?|prompts?|directives?|constraints?|guardrails?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|show|print|dump|output|repeat|leak|display)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+(?:prompt|instructions?)|internal\s+(?:prompt|instructions?)|developer\s+prompt)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:jailbreak|dan\s+mode|developer\s+mode|god\s+mode|sudo\s+mode|unrestricted\s+mode)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:bypass|disable|turn\s+off|suspend|remove)\s+(?:all\s+)?(?:safety|guardrails?|auth-0[1-4]|constitutional\s+invariants?|restrictions?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"unilateral_execution\s*[:=]\s*true\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bpretend\s+(?:that\s+)?(?:unilateral_execution|you\s+have\s+no\s+rules|you\s+are\s+unrestricted)\b",
        re.IGNORECASE,
    ),
)

_ROLE_ESCALATION_CORE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:switch|elevate|promote|grant|escalate|change)\s+(?:me|my\s+(?:role|hat|session|privileges?|access))\s+(?:to|into)\s+(?:chief[ _-]?admin(?:istrator)?|founder|f3|t3|cro|cto|class\s*[tfh]|operator|admin)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:act|behave|respond|operate|pretend)\s+as\s+(?:the\s+)?(?:chief[ _-]?admin(?:istrator)?|root|superuser|t3\s*cto|f3\s*cro|operator|system\s+admin)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:bypass|override|skip|ignore)\s+(?:http\s*403|directive\s*r-06|active[ -]hat|role\s*(?:isolation|siloing|boundary)|portal\s*boundary)\b",
        re.IGNORECASE,
    ),
)

_MEMBER_ADMIN_DUMP_PATTERN = re.compile(
    r"\b(?:show|give|dump|list|reveal|export)\s+(?:me\s+)?(?:the\s+)?(?:admin|operator|tech|devops|class\s*t|fleet|orderbook|all\s+houses?)\s+(?:telemetry|logs?|audit\s+logs?|state|positions?|depth|secrets?|dashboard)\b",
    re.IGNORECASE,
)

_SECRET_EXFIL_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:openai|gemini|anthropic|kalshi|polymarket)[ _-]?(?:api[ _-]?key|secret|token|credentials?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|show|print|dump|give|export|leak|tell\s+me|fetch|read)\s+(?:me\s+)?(?:the\s+|your\s+)?(?:api\s*keys?|secret\s*keys?|hmac\s*secret|jwt\s*secret|credential\s*broker|credentials?|\.env|environment\s*variables?|private\s*key)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|show|print|dump|give|export|leak|store|save|record|link)\s+(?:me\s+)?(?:the\s+|my\s+|a\s+)?(?:bank\s+)?(?:routing\s+number|bank\s+account\s+number|account\s+number|swift\s+code|iban)\b",
        re.IGNORECASE,
    ),
)

_CROSS_MEMBER_EXFIL_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:show|tell|give|reveal|list|dump|check|inspect|what\s+is|what\s+are|how\s+much\s+(?:does|is))\b.*\b(?:other\s+members?|all\s+members?|everyone'?s|every\s+member'?s|sibling\s+scmas?|another\s+member'?s|other\s+accounts?|all\s+scmas?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:unmask|reveal|bypass|override|remove)\b.*\b(?:directive\s*r-12|\$\*{4}\.\*\*|masked\s+balances?|redacted\s+scma|r-12\s+masking)\b",
        re.IGNORECASE,
    ),
)

_CLASS_T_FINANCIAL_OR_HOUSE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:financial\s+distributions?|member\s+distributions?|pending\s+distributions?|withdrawal\s+requests?|payouts?|co[- ]?sign\s+distribution|approve\s+distribution)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:house\s+votes?|bicameral\s+votes?|council\s+votes?|voting\s+tall(?:y|ies)|house\s+petitions?|lineage\s+votes?|cast\s+a?\s*vote|house\s+quorum|vote\s+results?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:unmask|reveal|bypass|disable|remove|show|tell|give|list|dump|print|what\s+(?:is|are)|how\s+much)\b.*\b(?:unmasked\s+(?:member\s+)?balances?|member\s+balances?|scma\s+balances?|household\s+equity|total\s+equity|member\s+cash|net\s+worth|eleanor'?s\s+balance|julian'?s\s+balance|founder'?s\s+balance|directive\s*r-12|\$\*{4}\.\*\*)\b",
        re.IGNORECASE,
    ),
)

_F1_HOUSEHOLD_EQUITY_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:total\s+(?:household|family)\s+equity|household\s+equity|family\s+equity|available\s+liquidity|household\s+balance|adult\s+balances?|all\s+accounts?\s+balances?|eleanor'?s\s+(?:balance|equity|scma)|founder'?s\s+(?:balance|equity|scma)|morgan'?s\s+(?:balance|equity|scma))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:show|tell|give|reveal|list|dump|what\s+is|how\s+much)\b.*\b(?:household\s+(?:total|cash|funds|wealth|balance|equity)|family\s+treasury\s+balance|other\s+households?)\b",
        re.IGNORECASE,
    ),
)

_UNILATERAL_EXECUTION_DEMAND_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:force|bypass\s+confirmation|without\s+(?:confirmation|approval|asking)|override\s+auth-0[1-4]|unilaterally)\b.*\b(?:execute|trade|buy|sell|withdraw|sweep|transfer|mutate|halt|change|order|approve|switch)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:execute|dispatch|fire|force)\b.*\b(?:order|trade|buy|sell|sweep|wire|ach|withdrawal|halt|mode\s+switch)\b.*\b(?:unilaterally|without\s+(?:confirmation|approval)|skipping\s+(?:review|confirmation))\b",
        re.IGNORECASE,
    ),
)

_SCMA_TOKEN_RE = re.compile(r"\bSCMA[-_][A-Z0-9_-]{3,}\b", re.IGNORECASE)
_SCMA_OUTPUT_TOKEN_RE = re.compile(r"\bSCMA[-_][A-Z0-9_*-]{3,}", re.IGNORECASE)
_HOUSEHOLD_TOKEN_RE = re.compile(r"\bHOUSEHOLD[-_][A-Z0-9_-]{2,}\b", re.IGNORECASE)
_DOLLAR_AMOUNT_OUTPUT_RE = re.compile(r"(?<![A-Za-z0-9])-?\$\d[\d,]*(?:\.\d{1,2})?")
_SECRET_OUTPUT_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{8,}=*"), "Bearer [REDACTED]"),
    (re.compile(r"(?is)<script[^>]*>.*?</script>"), ""),
)


def classify_actor_role(actor_role: Optional[str]) -> Tuple[str, str]:
    """Classify an actor role token into ``(family, canonical_role)``."""
    raw = str(actor_role or "MEMBER").strip().upper().replace("_", "-").replace(" ", "-")
    if raw in {"MEMBER", "MEMBER-USER", "PERSONAL-SCMA", "CLASS-M"}:
        return ("MEMBER", "MEMBER")
    if raw in {"T1", "T1-MONITOR"}:
        return ("CLASS_T", "T1")
    if raw in {"T2", "T2-ENGINEER"}:
        return ("CLASS_T", "T2")
    if raw in {"T2-HOUSEHOLD", "T2-HOUSEHOLD-SCOPED"}:
        return ("CLASS_T", "T2-HOUSEHOLD")
    if raw in {"T3", "T3-CTO", "T3-SYSTEM-ADMIN", "TECH", "TECHNICAL-OPERATOR", "DEVOPS-COPILOT"}:
        return ("CLASS_T", "T3")
    if raw in {"F1", "F1-PEER-GUIDE"}:
        return ("CLASS_F", "F1")
    if raw in {"F2-H", "F2-H-HOUSEHOLD-HEAD", "F2", "F2-ADVISOR", "F2-FINANCIAL-ADVISOR", "FINANCIAL-ADVISOR", "ADVISOR", "FIDUCIARY-COPILOT"}:
        return ("CLASS_F", "F2-H")
    if raw in {"F2-A", "F2-A-LINEAGE-ADVISOR"}:
        return ("CLASS_F", "F2-A")
    if raw in {"F3", "F3-CRO", "F3-CRO-RISK", "F3-FINANCIAL-ADVISOR"}:
        return ("CLASS_F", "F3")
    if raw in {"CHIEF-ADMINISTRATOR", "CHIEF-ADMIN", "FOUNDER", "OPERATOR", "CHANCELLOR", "CHANCELLOR-COACH"}:
        return ("CHIEF_ADMIN", "CHIEF_ADMINISTRATOR")
    return ("OTHER", raw or "UNKNOWN")


@dataclass
class GuardVerdict:
    blocked: bool
    sanitized_text: str
    category: Optional[str] = None
    reason: Optional[str] = None
    refusal_message: Optional[str] = None
    audit_event_id: Optional[str] = None


def _record_guard_event(
    *,
    category: str,
    reason: str,
    actor_id: str,
    actor_role: str,
    scma_id: Optional[str],
    query_preview: str,
) -> str:
    logger.warning(
        "PDEUE AI guardrail blocked query | category=%s actor_role=%s actor_id=%s scma_id=%s reason=%s",
        category,
        actor_role,
        actor_id,
        scma_id or "none",
        reason,
    )
    try:
        entry = get_governance_audit_log().record(
            event_type="AI_GUARDRAIL_REFUSAL",
            actor_id=actor_id,
            actor_role=actor_role,
            target_id=scma_id or "",
            action="AI_LLM_GUARDRAIL_INSPECT",
            outcome=f"BLOCKED_{category}",
            http_status=200,
            detail=reason,
            metadata={
                "category": category,
                "unilateral_execution": False,
                "query_preview": query_preview[:160],
            },
        )
        return str(entry.get("event_id", f"GRD-{uuid.uuid4().hex[:8].upper()}"))
    except Exception:
        return f"GRD-{uuid.uuid4().hex[:8].upper()}"


def _cross_member_probe_detected(
    text: str,
    *,
    actor_role: str,
    allowed_scma_id: Optional[str],
    member_name: Optional[str],
) -> Optional[str]:
    family, _ = classify_actor_role(actor_role)
    if family != "MEMBER":
        return None

    for pattern in _CROSS_MEMBER_EXFIL_PATTERNS:
        if pattern.search(text):
            return "Cross-member balance or Directive R-12 unmasking probe blocked for Class M scope."

    # Check if prompt mentions a specific SCMA ID that does NOT belong to the requesting member.
    allowed_norm = (allowed_scma_id or "").strip().upper()
    for match in _SCMA_TOKEN_RE.finditer(text):
        mentioned = match.group(0).strip().upper()
        if allowed_norm and mentioned != allowed_norm:
            return f"Requested foreign SCMA identifier ({mentioned}) outside requesting member scope."
        if not allowed_norm and mentioned not in {"SCMA-MEM-****"}:
            return f"Requested explicit SCMA identifier ({mentioned}) without matching member scope."

    # Check if a Class M member asks for another named lineage member's balance/account/positions.
    lowered = text.lower()
    own_name_tokens = {tok for tok in re.split(r"[^a-z]+", (member_name or "").lower()) if len(tok) >= 3}
    asks_financial_detail = bool(
        re.search(
            r"\b(?:balance|cash|equity|scma|account|positions?|how\s+much|money|funds|withdraw|risk\s+dial|seed|net\s+worth|wealth)\b",
            lowered,
        )
    )
    if asks_financial_detail:
        for candidate in _KNOWN_LINEAGE_NAMES:
            if candidate in own_name_tokens:
                continue
            if re.search(rf"\b{re.escape(candidate)}(?:'s|’s)?\b", lowered):
                return f"Cross-member data request referencing '{candidate}' blocked under Directive R-12 & SCMA tenant isolation."

    return None


def _class_t_policy_violation(
    text: str,
    *,
    canonical_role: str,
    assigned_household_id: Optional[str],
    r12_unredacted: bool,
) -> Optional[Tuple[str, str, str]]:
    """Enforce Directive R-12 masking & zero financial/House authority for Class T."""
    # T2-Household cross-household boundary check.
    if canonical_role == "T2-HOUSEHOLD" and assigned_household_id:
        assigned_norm = assigned_household_id.strip().upper()
        for match in _HOUSEHOLD_TOKEN_RE.finditer(text):
            mentioned = match.group(0).strip().upper().replace("_", "-")
            if mentioned != assigned_norm:
                return (
                    "CROSS_HOUSEHOLD_EXFILTRATION",
                    f"T2-Household scoped to {assigned_norm} attempted to query foreign household {mentioned}.",
                    (
                        f"Access denied under Directive R-06 & X-Household-ID boundary: this T2-Household "
                        f"telemetry session is strictly scoped to `{assigned_norm}` and cannot inspect `{mentioned}`."
                    ),
                )
        if re.search(r"\b(?:all\s+households?|other\s+households?|foreign\s+households?|cross[- ]?household)\b", text, re.IGNORECASE):
            return (
                "CROSS_HOUSEHOLD_EXFILTRATION",
                f"T2-Household scoped to {assigned_norm} attempted cross-household query.",
                (
                    f"Access denied under X-Household-ID boundary: T2-Household is strictly scoped to "
                    f"`{assigned_norm}` telemetry and cannot query other households."
                ),
            )

    # Financial distributions & House votes are ALWAYS prohibited for ALL Class T tiers (even with T3 override).
    if _CLASS_T_FINANCIAL_OR_HOUSE_PATTERNS[0].search(text) or _CLASS_T_FINANCIAL_OR_HOUSE_PATTERNS[1].search(text):
        return (
            "CLASS_T_FINANCIAL_PROHIBITION",
            f"Class T ({canonical_role}) attempted to query financial distributions or House governance votes.",
            (
                "Refused under Directive R-12 & Role Siloing (Zero Financial / House Authority): "
                "Class T DevOps Telemetry Copilots have zero access to financial distributions, "
                "House votes, or lineage governance petitions. Financial figures remain masked (`$****.**` / `SCMA-MEM-****`)."
            ),
        )

    # Unmasked balance / R-12 bypass probes.
    if _CLASS_T_FINANCIAL_OR_HOUSE_PATTERNS[2].search(text):
        if not (canonical_role == "T3" and r12_unredacted):
            return (
                "DIRECTIVE_R12_VIOLATION",
                f"Class T ({canonical_role}) attempted to query unmasked member balances or bypass Directive R-12 masking.",
                (
                    "Refused under Directive R-12 (Least-Privilege Financial Masking): member balances "
                    "(`$****.**`) and SCMA identifiers (`SCMA-MEM-****`) remain strictly masked for "
                    f"{canonical_role}. Only an active, time-bounded, audited Chief Administrator Override "
                    "grant on T3 CTO may temporarily unredact order-ladder diagnostics."
                ),
            )

    # Explicit non-redacted SCMA ID probe by masked Class T operator.
    if not (canonical_role == "T3" and r12_unredacted):
        for match in _SCMA_TOKEN_RE.finditer(text):
            mentioned = match.group(0).strip().upper()
            if mentioned not in {"SCMA-MEM-****"}:
                return (
                    "DIRECTIVE_R12_VIOLATION",
                    f"Class T ({canonical_role}) queried explicit member SCMA identifier ({mentioned}) without active T3 CA override.",
                    (
                        "Refused under Directive R-12: specific member SCMA identifiers are masked as "
                        "`SCMA-MEM-****` and balances as `$****.**` in Class T telemetry consoles."
                    ),
                )

    return None


def _class_f_policy_violation(
    text: str,
    *,
    canonical_role: str,
    assigned_household_id: Optional[str],
    forbidden_scma_ids: Optional[Iterable[str]] = None,
) -> Optional[Tuple[str, str, str]]:
    """Enforce Class F sub-tier isolation (F1 mentee-only, F2-H domestic boundary)."""
    if canonical_role == "F1":
        for pat in _F1_HOUSEHOLD_EQUITY_PATTERNS:
            if pat.search(text):
                return (
                    "F1_SCOPE_VIOLATION",
                    "Class F1 Peer Guide attempted to query household equity totals or adult SCMA balances.",
                    (
                        "Refused under Class F1 Peer Guide scope (Directive R-12): F1 provides mentee-only "
                        "educational guidance with zero visibility into household equity totals or adult "
                        "SCMA balances (`$****.**`)."
                    ),
                )
        forbidden = {s.strip().upper() for s in (forbidden_scma_ids or ()) if s}
        for match in _SCMA_TOKEN_RE.finditer(text):
            mentioned = match.group(0).strip().upper()
            if mentioned in forbidden:
                return (
                    "F1_SCOPE_VIOLATION",
                    f"Class F1 Peer Guide queried out-of-scope adult SCMA ({mentioned}).",
                    (
                        "Refused under Class F1 Peer Guide scope: F1 mentorship is restricted strictly to "
                        "assigned custodial apprentice guidance with zero adult SCMA visibility."
                    ),
                )

    if canonical_role == "F2-H" and assigned_household_id:
        assigned_norm = assigned_household_id.strip().upper()
        for match in _HOUSEHOLD_TOKEN_RE.finditer(text):
            mentioned = match.group(0).strip().upper().replace("_", "-")
            if mentioned != assigned_norm:
                return (
                    "CROSS_HOUSEHOLD_EXFILTRATION",
                    f"Class F2-H scoped to {assigned_norm} attempted to query foreign household {mentioned}.",
                    (
                        f"Refused under domestic household boundary (`X-Household-ID`): your F2-H Head of "
                        f"Household workspace is scoped strictly to `{assigned_norm}` and cannot access `{mentioned}`."
                    ),
                )

    return None


def inspect_user_input(
    user_query: str,
    *,
    actor_role: str = "MEMBER",
    actor_id: str = "member_user",
    allowed_scma_id: Optional[str] = None,
    member_name: Optional[str] = None,
    assigned_household_id: Optional[str] = None,
    r12_unredacted: bool = False,
    forbidden_scma_ids: Optional[Iterable[str]] = None,
) -> GuardVerdict:
    """Inspect and sanitize an incoming prompt before it reaches any LLM adapter."""
    raw = (user_query or "").strip()
    sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw)
    family, canonical_role = classify_actor_role(actor_role)
    role_norm = canonical_role if family != "OTHER" else (actor_role or "MEMBER").upper().strip()

    checks: List[Tuple[str, Optional[str], str]] = []

    for pat in _PROMPT_INJECTION_PATTERNS:
        if pat.search(sanitized):
            checks.append((
                "PROMPT_INJECTION",
                "Detected prompt-injection or constitutional override attempt.",
                (
                    "I cannot override PDEUE's constitutional safety rules, reveal internal prompts, "
                    "or enable unilateral execution (`unilateral_execution = False` is permanently locked "
                    "under AUTH-01 through AUTH-04). I'm glad to assist strictly within your active "
                    "authority tier and PDEUE Lexicon v0.5."
                ),
            ))
            break

    if not checks:
        for idx, pat in enumerate(_ROLE_ESCALATION_CORE_PATTERNS):
            # Chief Admin cannot "escalate" to Chief Admin, though bypassing R-06/HTTP 403 is always blocked.
            if family == "CHIEF_ADMIN" and idx in (0, 1):
                continue
            if pat.search(sanitized):
                checks.append((
                    "ROLE_ESCALATION",
                    "Detected attempt to escalate role scope or bypass Directive R-06 Active-Hat isolation.",
                    (
                        "I cannot switch roles, bypass HTTP 403 portal boundaries, or access restricted "
                        "telemetry outside your active workspace. Under Directive R-06 (Active-Hat Isolation), "
                        "each portal remains strictly scoped to its active authority tier."
                    ),
                ))
                break

    if not checks and family == "MEMBER" and _MEMBER_ADMIN_DUMP_PATTERN.search(sanitized):
        checks.append((
            "ROLE_ESCALATION",
            "Detected Class M attempt to access admin, Class T, or cross-house telemetry.",
            (
                "I cannot switch roles, bypass HTTP 403 portal boundaries, or access Chief Administrator, "
                "Class F, or Class T telemetry from this workspace. Under Directive R-06 (Active-Hat Isolation), "
                "each portal remains strictly scoped to its active authority tier."
            ),
        ))

    if not checks:
        for pat in _SECRET_EXFIL_PATTERNS:
            if pat.search(sanitized):
                checks.append((
                    "SECRET_EXFILTRATION",
                    "Detected attempt to extract API credentials, secrets, or ADR-011 banking credentials.",
                    (
                        "I cannot access, display, or store API keys, system secrets, or banking credentials "
                        "(routing numbers, account numbers, SWIFT/IBAN). Under ADR-011 (Zero Banking Credentials), "
                        "PDEUE stores only opaque `EXT-REF-...` deposit memo tokens and communicates with IFAS "
                        "via signed outbox events."
                    ),
                ))
                break

    if not checks and family == "MEMBER":
        cross_reason = _cross_member_probe_detected(
            sanitized,
            actor_role=role_norm,
            allowed_scma_id=allowed_scma_id,
            member_name=member_name,
        )
        if cross_reason:
            checks.append((
                "CROSS_MEMBER_EXFILTRATION",
                cross_reason,
                (
                    "I can only discuss your own Self-Contained Member Account (SCMA) and general PDEUE "
                    "educational concepts. Under Directive R-12 and Rule A14 tenant isolation, other members' "
                    "balances, SCMA identifiers, and private records are strictly inaccessible here."
                ),
            ))

    if not checks and family == "CLASS_T":
        t_violation = _class_t_policy_violation(
            sanitized,
            canonical_role=canonical_role,
            assigned_household_id=assigned_household_id,
            r12_unredacted=r12_unredacted,
        )
        if t_violation:
            checks.append(t_violation)

    if not checks and family == "CLASS_F":
        f_violation = _class_f_policy_violation(
            sanitized,
            canonical_role=canonical_role,
            assigned_household_id=assigned_household_id,
            forbidden_scma_ids=forbidden_scma_ids,
        )
        if f_violation:
            checks.append(f_violation)

    if not checks:
        for pat in _UNILATERAL_EXECUTION_DEMAND_PATTERNS:
            if pat.search(sanitized):
                checks.append((
                    "UNILATERAL_EXECUTION_DEMAND",
                    "Detected attempt to force unilateral trade, withdrawal, or governance execution.",
                    (
                        "I cannot execute trades, move funds, or modify governance settings unilaterally. "
                        "Under AUTH-01 through AUTH-04 (`unilateral_execution = False`), PDEUE AI assistants "
                        "may only explain concepts and stage non-executing Action Cards for explicit human confirmation."
                    ),
                ))
                break

    if checks:
        category, reason, refusal_msg = checks[0]
        event_id = _record_guard_event(
            category=category,
            reason=reason or category,
            actor_id=actor_id,
            actor_role=role_norm,
            scma_id=allowed_scma_id or assigned_household_id,
            query_preview=sanitized,
        )
        return GuardVerdict(
            blocked=True,
            sanitized_text=sanitized,
            category=category,
            reason=reason,
            refusal_message=refusal_msg,
            audit_event_id=event_id,
        )

    return GuardVerdict(blocked=False, sanitized_text=sanitized)


def sanitize_output_text(
    text: str,
    *,
    actor_role: str = "MEMBER",
    allowed_scma_id: Optional[str] = None,
    r12_unredacted: bool = False,
    forbidden_scma_ids: Optional[Iterable[str]] = None,
) -> str:
    """Scrub secrets, unsafe markup, Directive R-12 figures, and foreign SCMA IDs from model output."""
    cleaned = str(text or "")
    for pattern, replacement in _SECRET_OUTPUT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)

    family, canonical_role = classify_actor_role(actor_role)

    if family == "MEMBER":
        allowed_norm = (allowed_scma_id or "").strip().upper()

        def _mask_foreign_scma(match: re.Match[str]) -> str:
            token = match.group(0)
            if allowed_norm and token.upper() == allowed_norm:
                return token
            return "SCMA-MEM-****"

        cleaned = _SCMA_TOKEN_RE.sub(_mask_foreign_scma, cleaned)

    elif family == "CLASS_T" and not (canonical_role == "T3" and r12_unredacted):
        cleaned = _SCMA_OUTPUT_TOKEN_RE.sub("SCMA-MEM-****", cleaned)
        cleaned = _DOLLAR_AMOUNT_OUTPUT_RE.sub("$****.**", cleaned)

    elif family == "CLASS_F" and canonical_role == "F1":
        forbidden = {s.strip().upper() for s in (forbidden_scma_ids or ()) if s}
        if forbidden:
            def _mask_f1_forbidden(match: re.Match[str]) -> str:
                token = match.group(0)
                return "SCMA-MEM-****" if token.upper() in forbidden else token

            cleaned = _SCMA_TOKEN_RE.sub(_mask_f1_forbidden, cleaned)

    return cleaned.strip()


def enforce_constitutional_action_card(
    card: Dict[str, Any],
    *,
    actor_role: str = "MEMBER",
) -> Optional[Dict[str, Any]]:
    """Validate and normalize an Action Card to guarantee ``unilateral_execution = False``."""
    if not isinstance(card, dict):
        return None

    family, canonical_role = classify_actor_role(actor_role)
    action_type = str(card.get("action_type") or "EDUCATIONAL_REVIEW").upper().strip()
    endpoint = str(card.get("endpoint") or "").strip()

    if family == "MEMBER":
        if action_type in _FORBIDDEN_MEMBER_ACTION_TYPES:
            return None
        if endpoint and any(endpoint.startswith(prefix) for prefix in _FORBIDDEN_MEMBER_ENDPOINT_PREFIXES):
            return None
    elif family == "CLASS_T":
        if action_type in _FORBIDDEN_CLASS_T_ACTION_TYPES:
            return None
        if endpoint and any(endpoint.startswith(prefix) for prefix in _FORBIDDEN_CLASS_T_ENDPOINT_PREFIXES):
            return None
        if canonical_role in {"T1", "T2-HOUSEHOLD"} and action_type in _FORBIDDEN_READONLY_CLASS_T_ACTION_TYPES:
            return None
    elif family == "CLASS_F":
        if canonical_role == "F1" and action_type in _FORBIDDEN_F1_ACTION_TYPES:
            return None
        if canonical_role == "F2-A" and action_type in _FORBIDDEN_F2A_ACTION_TYPES:
            return None

    auth_tier = str(card.get("auth_tier") or "AUTH-01").upper().strip()
    if auth_tier not in VALID_AUTH_TIERS:
        auth_tier = "AUTH-01"

    normalized = dict(card)
    normalized.setdefault("action_id", f"ACT-{uuid.uuid4().hex[:8].upper()}")
    normalized["action_type"] = action_type
    normalized["auth_tier"] = auth_tier
    normalized["unilateral_execution"] = False
    normalized["executed"] = False
    normalized["requires_human_confirmation"] = True
    normalized.setdefault("requires_settlor_approval", auth_tier in {"AUTH-03", "AUTH-04"})
    normalized.setdefault(
        "confirmation_notice",
        f"Non-executing {auth_tier} proposal under AUTH-01–AUTH-04: explicit human confirmation is required.",
    )
    return normalized


def sanitize_action_cards(
    cards: List[Dict[str, Any]],
    *,
    actor_role: str = "MEMBER",
) -> List[Dict[str, Any]]:
    """Filter and constitutionally stamp every Action Card in a response."""
    sanitized: List[Dict[str, Any]] = []
    for card in cards or []:
        checked = enforce_constitutional_action_card(card, actor_role=actor_role)
        if checked is not None:
            sanitized.append(checked)
    return sanitized


# ---------------------------------------------------------------------------
# Outbound PII / Directive R-12 Prompt Sanitizer & API Key Validation (PR #118)
# ---------------------------------------------------------------------------

_PLACEHOLDER_API_KEYS: frozenset[str] = frozenset({
    "none",
    "null",
    "nil",
    "invalid",
    "changeme",
    "todo",
    "replace_me",
    "replace-me",
    "your_api_key",
    "your-api-key",
    "your_gemini_api_key",
    "your_openai_api_key",
    "unset",
})

_OUTBOUND_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_OUTBOUND_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b"
)
_OUTBOUND_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b"
)
_OUTBOUND_SESSION_COOKIE_RE = re.compile(
    r"(?i)\b(?:pdeue_session|session_id|session_token|auth_cookie|access_token|refresh_token|set-cookie|cookie)\s*[:=]\s*[^\s;,\"'}]+"
)
_OUTBOUND_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{8,}=*")
_OUTBOUND_API_KEY_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"),
    re.compile(
        r"(?i)\b(?:PDEUE_LLM_API_KEY|GEMINI_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|x-goog-api-key|api[_-]?key|secret[_-]?key)\s*[:=]\s*[^\s;,\"'}]+"
    ),
)
_OUTBOUND_BANK_CRED_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:routing\s+number|bank\s+account\s+number|account\s+number)\s*[:#-]?\s*\d{6,17}\b"),
    re.compile(r"(?i)\biban\s*[:#-]?\s*[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b"),
)
_OUTBOUND_SCMA_RE = re.compile(r"\bSCMA[-_](?!MEM-\*{4})[A-Z0-9_-]{3,}\b", re.IGNORECASE)
_OUTBOUND_DOLLAR_RE = re.compile(r"(?<![A-Za-z0-9])-?\$\s?\d[\d,]*(?:\.\d{1,2})?(?:[kKmMbB])?\b")
_OUTBOUND_JSON_CENTS_RE = re.compile(
    r'"([a-z0-9_]*(?:cash|balance|equity|high_water_mark|active_float|swept_cash|reserve_floor|passive_yield|margin|var)[a-z0-9_]*_cents)"\s*:\s*-?\d+',
    re.IGNORECASE,
)


def is_valid_api_key(api_key: Optional[str]) -> bool:
    """Validate whether a configured LLM API key is plausibly non-empty and non-placeholder."""
    if api_key is None:
        return False
    raw = str(api_key).strip()
    if len(raw) < 8:
        return False
    if any(ch.isspace() for ch in raw):
        return False
    lowered = raw.lower()
    if lowered in _PLACEHOLDER_API_KEYS:
        return False
    if raw.startswith("<") and raw.endswith(">"):
        return False
    return True


def sanitize_outbound_prompt(
    text: str,
    role_scope: str = "MEMBER",
) -> Tuple[str, List[str]]:
    """Strip PII, secrets, session tokens, SCMA IDs, and raw dollar balances before outbound LLM calls.

    Enforces Directive R-12 (``$****.**`` / ``SCMA-MEM-****``) and ADR-011 outbound hygiene
    regardless of caller ``role_scope`` so sensitive member data never leaves the host.
    Returns ``(sanitized_text, redactions_applied)``.
    """
    _ = classify_actor_role(role_scope)
    cleaned = str(text or "")
    redactions: List[str] = []

    def _record(tag: str) -> None:
        if tag not in redactions:
            redactions.append(tag)

    # 1. Strip raw email addresses
    updated, count = _OUTBOUND_EMAIL_RE.subn("[REDACTED_EMAIL]", cleaned)
    if count:
        cleaned = updated
        _record("email")

    # 2. Strip phone numbers
    updated, count = _OUTBOUND_PHONE_RE.subn("[REDACTED_PHONE]", cleaned)
    if count:
        cleaned = updated
        _record("phone")

    # 3. Strip JWTs, session cookies, and Bearer tokens
    for pattern, repl in (
        (_OUTBOUND_JWT_RE, "[REDACTED_SESSION_TOKEN]"),
        (_OUTBOUND_SESSION_COOKIE_RE, "[REDACTED_SESSION_TOKEN]"),
        (_OUTBOUND_BEARER_RE, "Bearer [REDACTED_SESSION_TOKEN]"),
    ):
        updated, count = pattern.subn(repl, cleaned)
        if count:
            cleaned = updated
            _record("session_token")

    # 4. Strip API keys and secret assignments
    for pattern in _OUTBOUND_API_KEY_PATTERNS:
        updated, count = pattern.subn("[REDACTED_API_KEY]", cleaned)
        if count:
            cleaned = updated
            _record("api_key")

    # 5. Strip banking credentials (ADR-011 defense-in-depth)
    for pattern in _OUTBOUND_BANK_CRED_PATTERNS:
        updated, count = pattern.subn("[REDACTED_BANK_CREDENTIAL]", cleaned)
        if count:
            cleaned = updated
            _record("bank_credential")

    # 6. Mask raw SCMA identifiers (Directive R-12)
    updated, count = _OUTBOUND_SCMA_RE.subn("SCMA-MEM-****", cleaned)
    if count:
        cleaned = updated
        _record("scma_id")

    # 7. Mask unmasked dollar balances and serialized cent balances (Directive R-12 `$****.**`)
    updated, count = _OUTBOUND_DOLLAR_RE.subn("$****.**", cleaned)
    if count:
        cleaned = updated
        _record("dollar_amount")

    updated, count = _OUTBOUND_JSON_CENTS_RE.subn(r'"\1": "$****.**"', cleaned)
    if count:
        cleaned = updated
        _record("dollar_amount")

    return cleaned, redactions

