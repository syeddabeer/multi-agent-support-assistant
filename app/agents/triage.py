from __future__ import annotations

import logging
import re

from app import llm as llm_mod
from app.llm import LLMError
from app.schemas import AgentName, Intent, TriageDecision

log = logging.getLogger("agents.triage")

CONFIDENCE_FALLBACK = 0.5

_INTENT_TO_AGENT = {
    Intent.CATALOG_SEARCH: AgentName.CATALOG,
    Intent.SUBSCRIPTION_QUESTION: AgentName.SUBSCRIPTION,
    Intent.RENTAL_HISTORY: AgentName.RENTAL_HISTORY,
    Intent.KNOWLEDGE_QUESTION: AgentName.KNOWLEDGE,
    Intent.HUMAN_HANDOFF: AgentName.HUMAN_HANDOFF,
    Intent.UNKNOWN: AgentName.KNOWLEDGE,
}

_SYSTEM = """<<TRIAGE_SYS_v1>>
You route customer support messages for a streaming and rental platform.

Pick exactly one intent from this list and the matching agent:

- catalog_search        → CatalogAgent       (questions about films, titles, genres, streaming availability, rental price)
- subscription_question → SubscriptionAgent  (questions about the user's plan, status, renewal, auto-renew)
- rental_history        → RentalHistoryAgent (questions about what the user rented or watched recently)
- knowledge_question    → KnowledgeAgent     (general support questions: how do I…, payment methods, password reset)
- human_handoff         → HumanHandoffAgent  (the user asks to talk to a human, demands escalation, or requests an account mutation)
- unknown               → use only if the message is empty, gibberish, or off-topic

Return a confidence between 0 and 1 reflecting how certain you are. If the message is ambiguous, return a confidence below 0.6.
The "reason" field should be one short sentence."""


# Cheap heuristic patterns for offline fallback when the LLM is unreachable.
_HEURISTICS: list[tuple[re.Pattern[str], Intent]] = [
    (re.compile(r"\b(human|agent|representative|escalate)\b", re.I), Intent.HUMAN_HANDOFF),
    (re.compile(r"\b(cancel|refund|delete\s+my\s+account)\b", re.I), Intent.HUMAN_HANDOFF),
    (re.compile(r"\b(stream(ing)?|available|watch)\b.*\b(film|movie|title|alien|matrix)\b", re.I), Intent.CATALOG_SEARCH),
    (re.compile(r"\b(my )?(subscription|plan|renew|auto[- ]renew)\b", re.I), Intent.SUBSCRIPTION_QUESTION),
    (re.compile(r"\b(rented|rental|history|what (have|did) i (watch|rent))\b", re.I), Intent.RENTAL_HISTORY),
    (re.compile(r"\b(password|payment method|update|how do i|reset)\b", re.I), Intent.KNOWLEDGE_QUESTION),
]


def _heuristic_decision(message: str) -> TriageDecision:
    for pattern, intent in _HEURISTICS:
        if pattern.search(message):
            return TriageDecision(
                intent=intent,
                selected_agent=_INTENT_TO_AGENT[intent],
                confidence=0.55,
                reason=f"heuristic pattern matched for {intent.value}",
            )
    return TriageDecision(
        intent=Intent.KNOWLEDGE_QUESTION,
        selected_agent=AgentName.KNOWLEDGE,
        confidence=0.3,
        reason="no pattern matched; defaulting to knowledge",
    )


class TriageAgent:
    name = AgentName.TRIAGE

    def classify(self, message: str) -> TriageDecision:
        try:
            decision = llm_mod.complete_structured(_SYSTEM, message, TriageDecision, temperature=0.0)
        except LLMError:
            log.warning("triage_llm_failed_falling_back_to_heuristics")
            return _heuristic_decision(message)
        except Exception:
            log.exception("triage_llm_unexpected_error")
            return _heuristic_decision(message)

        # Force agent/intent consistency — the model occasionally picks a valid
        # intent but the wrong agent label. We trust the intent here.
        decision.selected_agent = _INTENT_TO_AGENT[decision.intent]

        # Map unknown intent to knowledge_question fallback
        if decision.intent == Intent.UNKNOWN:
            decision.intent = Intent.KNOWLEDGE_QUESTION
            decision.selected_agent = AgentName.KNOWLEDGE
            decision.confidence = min(decision.confidence, 0.4)
            log.info("triage_unknown_mapped_to_knowledge")

        if decision.confidence < CONFIDENCE_FALLBACK:
            log.info("triage_low_confidence", extra={"confidence": decision.confidence})
        return decision
