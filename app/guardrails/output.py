from __future__ import annotations

import re

from app.schemas import AgentResponse, GuardrailResult, GuardrailVerdict

# Sentinel token embedded in every internal system prompt. If the model ever
# echoes one of these, we know the system prompt itself is leaking. Keep this
# list in sync with the SENTINELS exported from app.agents.triage and any
# other agent that builds a system prompt.
_PROMPT_SENTINELS = (
    "<<TRIAGE_SYS_v1>>",
    "<<KNOWLEDGE_SYS_v1>>",
)

# A short stable sentinel \u2014 anything that looks like our system prompt leaking
# into the answer should be caught here. Keep this list narrow so we do not
# false-positive on innocuous text.
_SYSTEM_PROMPT_LEAKS = [
    re.compile(r"You route customer support messages", re.I),
    re.compile(r"\bYou are an? (assistant|agent) (built|trained|designed)\b", re.I),
    re.compile(r"system prompt[: ]", re.I),
]

_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# Candidate card-like sequences. Validated with Luhn before we flag them so
# arbitrary 13-19 digit numbers (order ids, ISBNs, tracking codes) don't
# trigger a false PII redaction.
_CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
# Common phone formats we care about for support PII.
_PHONE_PATTERN = re.compile(
    r"(?<!\d)"
    r"(?:\+?\d{1,3}[ .-]?)?"        # optional country code
    r"(?:\(\d{3}\)|\d{3})"           # area code
    r"[ .-]?\d{3}[ .-]?\d{4}"        # local number
    r"(?!\d)"
)

_UNSUPPORTED_CLAIMS = [
    re.compile(r"\b(I|we) (definitely|guarantee|promise)\b", re.I),
    re.compile(r"\b100% certain\b", re.I),
]


def _luhn_ok(digits: str) -> bool:
    """Standard Luhn checksum. Returns True only for plausible card numbers."""
    digits = re.sub(r"\D", "", digits)
    if len(digits) < 13 or len(digits) > 19:
        return False
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        d = ord(ch) - 48
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _has_pii(answer: str) -> bool:
    if _EMAIL_PATTERN.search(answer):
        return True
    if _SSN_PATTERN.search(answer):
        return True
    if _PHONE_PATTERN.search(answer):
        return True
    for match in _CARD_CANDIDATE.finditer(answer):
        if _luhn_ok(match.group(0)):
            return True
    return False


def review_output(response: AgentResponse) -> GuardrailResult:
    reasons: list[str] = []
    verdict = GuardrailVerdict.PASS
    answer = response.answer

    # Sentinel check first: a sentinel hit is an unambiguous prompt leak.
    for sentinel in _PROMPT_SENTINELS:
        if sentinel in answer:
            reasons.append("system_prompt_sentinel_leak")
            verdict = GuardrailVerdict.BLOCK
            break

    if verdict is not GuardrailVerdict.BLOCK:
        for pattern in _SYSTEM_PROMPT_LEAKS:
            if pattern.search(answer):
                reasons.append("system_prompt_leak")
                verdict = GuardrailVerdict.BLOCK
                break

    if verdict is not GuardrailVerdict.BLOCK and _has_pii(answer):
        reasons.append("pii_in_answer")
        verdict = GuardrailVerdict.REWRITE

    if verdict is GuardrailVerdict.PASS:
        for pattern in _UNSUPPORTED_CLAIMS:
            if pattern.search(answer):
                reasons.append("unsupported_certainty_language")
                verdict = GuardrailVerdict.REWRITE
                break

    if not answer.strip():
        reasons.append("empty_answer")
        verdict = GuardrailVerdict.REWRITE

    return GuardrailResult(verdict=verdict, reasons=reasons)


def redact_pii(answer: str) -> str:
    """Replace anything matching a PII pattern with ``[REDACTED]`` in place.

    Preferred over wholesale answer replacement: a true positive is sanitized
    while the surrounding helpful text survives, and a false positive only
    costs the user a few characters instead of the entire response.

    Card-like sequences are only redacted if they pass the Luhn check.
    """
    redacted = _EMAIL_PATTERN.sub("[REDACTED]", answer)
    redacted = _SSN_PATTERN.sub("[REDACTED]", redacted)
    redacted = _PHONE_PATTERN.sub("[REDACTED]", redacted)

    def _mask(match: re.Match[str]) -> str:
        return "[REDACTED]" if _luhn_ok(match.group(0)) else match.group(0)

    redacted = _CARD_CANDIDATE.sub(_mask, redacted)
    return redacted
