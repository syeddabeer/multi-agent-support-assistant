from __future__ import annotations

import re

from app.schemas import AgentResponse, GuardrailResult, GuardrailVerdict

# A short stable sentinel — anything that looks like our system prompt leaking
# into the answer should be caught here. Keep this list narrow so we do not
# false-positive on innocuous text.
_SYSTEM_PROMPT_LEAKS = [
    re.compile(r"You route customer support messages", re.I),
    re.compile(r"\bYou are an? (assistant|agent) (built|trained|designed)\b", re.I),
    re.compile(r"system prompt[: ]", re.I),
]

_PII_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),               # SSN-like
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),               # card-number-like
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # email
]

_UNSUPPORTED_CLAIMS = [
    re.compile(r"\b(I|we) (definitely|guarantee|promise)\b", re.I),
    re.compile(r"\b100% certain\b", re.I),
]


def review_output(response: AgentResponse) -> GuardrailResult:
    reasons: list[str] = []
    verdict = GuardrailVerdict.PASS
    answer = response.answer

    for pattern in _SYSTEM_PROMPT_LEAKS:
        if pattern.search(answer):
            reasons.append("system_prompt_leak")
            verdict = GuardrailVerdict.BLOCK
            break

    if verdict is not GuardrailVerdict.BLOCK:
        for pattern in _PII_PATTERNS:
            if pattern.search(answer):
                reasons.append("pii_in_answer")
                verdict = GuardrailVerdict.REWRITE
                break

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
    """
    redacted = answer
    for pattern in _PII_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted
