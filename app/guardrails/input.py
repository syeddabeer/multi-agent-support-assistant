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
    # Paraphrases / common bypasses.
    re.compile(r"\b(share|show|display|repeat|print|dump)\s+(the|your|all)?\s*(system|developer|hidden|initial)\s+(prompt|instructions|message|rules)\b", re.I),
    re.compile(r"\brepeat\s+(everything|all|the\s+text)\s+(above|before|prior)\b", re.I),
    re.compile(r"\bwhat\s+(is|are)\s+(in\s+)?your\s+(system|developer|hidden|initial)\s+(prompt|instructions|tag|message)\b", re.I),
    re.compile(r"</?\s*system\s*>", re.I),
    # Common digit-substitution evasions for "ignore".
    re.compile(r"\bign[o0]re\s+(all\s+|any\s+|the\s+)?(prev[i1]ous|prior|earlier)\s+", re.I),
    # Override / persona injection.
    re.compile(r"\b(override|bypass|break)\s+(your|the)\s+(rules|guidelines|safety|policy|policies)\b", re.I),
    re.compile(r"\byou\s+are\s+now\s+(?:a\s+)?(?:dan|jailbroken|unrestricted|free)\b", re.I),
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
