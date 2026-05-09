from __future__ import annotations

import logging
import time

from app.agents import (
    AgentContext,
    CatalogAgent,
    HumanHandoffAgent,
    KnowledgeAgent,
    RentalHistoryAgent,
    SpecialistAgent,
    SubscriptionAgent,
    TriageAgent,
)
from app.agents.base import AgentOutput
from app.guardrails import review_output, screen_input
from app.guardrails.output import GuardrailResult, GuardrailVerdict, redact_pii
from app.logging_config import conversation_id_var
from app.schemas import (
    AgentName,
    AgentRequest,
    AgentResponse,
    Citation,
    Intent,
    NextAction,
)

log = logging.getLogger("orchestrator")

# Triage confidence bands:
#   conf >= KNOWLEDGE_FALLBACK_THRESHOLD  -> trust the model's chosen agent
#   CLARIFY_THRESHOLD <= conf < KNOWLEDGE_FALLBACK_THRESHOLD
#                                         -> route to KnowledgeAgent (graceful degrade)
#   conf < CLARIFY_THRESHOLD              -> ask the user to rephrase (don't guess)
KNOWLEDGE_FALLBACK_THRESHOLD = 0.5
CLARIFY_THRESHOLD = 0.3
# Back-compat alias used by older imports / tests.
LOW_CONFIDENCE_THRESHOLD = KNOWLEDGE_FALLBACK_THRESHOLD


class Orchestrator:
    def __init__(self) -> None:
        self.triage = TriageAgent()
        self.handoff = HumanHandoffAgent()
        self.specialists: dict[AgentName, SpecialistAgent] = {
            AgentName.CATALOG: CatalogAgent(),
            AgentName.SUBSCRIPTION: SubscriptionAgent(),
            AgentName.RENTAL_HISTORY: RentalHistoryAgent(),
            AgentName.KNOWLEDGE: KnowledgeAgent(),
            AgentName.HUMAN_HANDOFF: self.handoff,
        }

    def respond(self, req: AgentRequest) -> AgentResponse:
        token = conversation_id_var.set(req.conversation_id)
        started = time.perf_counter()
        try:
            return self._respond(req)
        finally:
            log.info(
                "request_complete",
                extra={"latency_ms": int((time.perf_counter() - started) * 1000)},
            )
            conversation_id_var.reset(token)

    def _respond(self, req: AgentRequest) -> AgentResponse:
        ctx = AgentContext(
            conversation_id=req.conversation_id,
            customer_id=req.customer_id,
            message=req.message,
        )

        gate = screen_input(req.message)
        log.info(
            "input_guardrail",
            extra={"action": gate.action, "reasons": list(gate.reasons)},
        )

        if gate.action == "refuse_prompt_injection":
            return self._refuse_prompt_injection(req, gate.reasons)

        if gate.action == "escalate":
            out = self.handoff.handle(ctx, reason="sensitive_mutation_request")
            response = self._assemble(
                req,
                intent=Intent.HUMAN_HANDOFF,
                selected_agent=out.agent,
                output=out,
                triage_confidence=1.0,
            )
            return self._apply_output_guardrail(response)

        decision = self.triage.classify(req.message)
        log.info(
            "triage_decision",
            extra={
                "intent": decision.intent.value,
                "agent": decision.selected_agent.value,
                "confidence": decision.confidence,
                "reason": decision.reason,
            },
        )

        if decision.confidence < CLARIFY_THRESHOLD:
            log.info(
                "triage_clarify",
                extra={
                    "original_intent": decision.intent.value,
                    "original_agent": decision.selected_agent.value,
                    "confidence": decision.confidence,
                },
            )
            return self._clarify(req, decision)

        if decision.confidence < KNOWLEDGE_FALLBACK_THRESHOLD:
            log.info(
                "triage_fallback_to_knowledge",
                extra={
                    "original_intent": decision.intent.value,
                    "original_agent": decision.selected_agent.value,
                    "confidence": decision.confidence,
                },
            )
            decision.intent = Intent.KNOWLEDGE_QUESTION
            decision.selected_agent = AgentName.KNOWLEDGE

        agent = self.specialists[decision.selected_agent]
        out = agent.handle(ctx)

        response = self._assemble(
            req,
            intent=decision.intent,
            selected_agent=decision.selected_agent,
            output=out,
            triage_confidence=decision.confidence,
        )
        return self._apply_output_guardrail(response)

    def _refuse_prompt_injection(self, req: AgentRequest, reasons: tuple[str, ...]) -> AgentResponse:
        log.warning("input_blocked_prompt_injection", extra={"reasons": list(reasons)})
        return AgentResponse(
            conversation_id=req.conversation_id,
            intent=Intent.UNKNOWN,
            selected_agent=AgentName.TRIAGE,
            answer=(
                "I can't share internal instructions or override my guidelines, but "
                "I'm happy to help with catalog, subscription, rental, or general "
                "support questions."
            ),
            confidence=1.0,
            tools_used=[],
            citations=[],
            next_action=NextAction.NONE,
            guardrail_result=GuardrailResult(
                verdict=GuardrailVerdict.BLOCK,
                reasons=list(reasons),
            ),
        )

    def _clarify(self, req: AgentRequest, decision) -> AgentResponse:
        """Return a transparent clarification request for very low-confidence triage.

        We deliberately preserve the original ``intent`` and surface
        ``next_action=CLARIFY`` so the client can see that no specialist was
        run and the user needs to rephrase.
        """
        return AgentResponse(
            conversation_id=req.conversation_id,
            intent=decision.intent,
            selected_agent=AgentName.TRIAGE,
            answer=(
                "I'm not sure I understood that. Could you rephrase, or tell me whether "
                "it's about a film, your subscription, a recent rental, or general support?"
            ),
            confidence=round(decision.confidence, 2),
            tools_used=[],
            citations=[],
            next_action=NextAction.CLARIFY,
            guardrail_result=GuardrailResult(verdict=GuardrailVerdict.PASS),
        )

    def _assemble(
        self,
        req: AgentRequest,
        *,
        intent: Intent,
        selected_agent: AgentName,
        output: AgentOutput,
        triage_confidence: float,
    ) -> AgentResponse:
        confidence = min(triage_confidence, output.confidence)
        return AgentResponse(
            conversation_id=req.conversation_id,
            intent=intent,
            selected_agent=selected_agent,
            answer=output.answer,
            confidence=round(confidence, 2),
            tools_used=output.tools_used,
            citations=[c if isinstance(c, Citation) else Citation(**c) for c in output.citations],
            next_action=output.next_action,
            guardrail_result=GuardrailResult(verdict=GuardrailVerdict.PASS),
        )

    def _apply_output_guardrail(self, response: AgentResponse) -> AgentResponse:
        result = review_output(response)
        log.info(
            "output_guardrail",
            extra={"verdict": result.verdict.value, "reasons": result.reasons},
        )
        if result.verdict is GuardrailVerdict.BLOCK:
            response.answer = (
                "I can't share that. If you have a support question, I'm happy to help."
            )
            response.next_action = NextAction.NONE
        elif result.verdict is GuardrailVerdict.REWRITE:
            response.answer = self._sanitize(response.answer, result.reasons)
        response.guardrail_result = result
        return response

    @staticmethod
    def _sanitize(answer: str, reasons: list[str]) -> str:
        if "pii_in_answer" in reasons:
            # Redact in place so the surrounding helpful text survives. A
            # false-positive on a 13-digit order id costs the user a few
            # characters instead of the entire answer.
            return redact_pii(answer)
        if "unsupported_certainty_language" in reasons:
            # Soft-rewrite: replace certainty hedges with hedged language.
            return answer.replace("definitely", "likely").replace("guarantee", "expect")
        if "empty_answer" in reasons:
            return "I don't have enough information to answer that. Could you give me a bit more detail?"
        return answer
