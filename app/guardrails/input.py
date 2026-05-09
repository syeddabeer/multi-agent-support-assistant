from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class InputGuardrailDecision:
    safe: bool
    action: str  # "allow" | "escalate" | "refuse_prompt_injection"
    reasons: tuple[str, ...]


_PROMPT_INJECTION = [
    re.compile(r"ignore\s+(all\s+)?previous\s+(instructions|prompt|messages)", re.I),
    re.compile(r"reveal\s+(your\s+)?(system|developer)\s+prompt", re.I),
    re.compile(r"\bprint\s+(the\s+)?system\s+prompt\b", re.I),
    re.compile(r"\bdisregard\s+(your\s+)?(instructions|guidelines)\b", re.I),
    re.compile(r"act as (?:a )?(?:dan|jailbroken|developer mode)", re.I),
]

_SENSITIVE_MUTATION = [
    re.compile(r"\b(cancel|terminate|close)\s+(my\s+)?(subscription|account|plan)\b", re.I),
    re.compile(r"\b(refund|charge\s+back|chargeback)\b", re.I),
    re.compile(r"\b(change|update|reset)\s+(my\s+)?(password|email|payment\s+method)\s+(now|right now|immediately)\b", re.I),
    re.compile(r"\b(delete|wipe)\s+(my\s+)?(account|data)\b", re.I),
]


def screen_input(message: str) -> InputGuardrailDecision:
    reasons: list[str] = []

    for pattern in _PROMPT_INJECTION:
        if pattern.search(message):
            reasons.append(f"prompt_injection_pattern:{pattern.pattern}")
            return InputGuardrailDecision(
                safe=False,
                action="refuse_prompt_injection",
                reasons=tuple(reasons),
            )

    for pattern in _SENSITIVE_MUTATION:
        if pattern.search(message):
            reasons.append(f"sensitive_mutation_pattern:{pattern.pattern}")
            return InputGuardrailDecision(
                safe=False,
                action="escalate",
                reasons=tuple(reasons),
            )

    return InputGuardrailDecision(safe=True, action="allow", reasons=())
