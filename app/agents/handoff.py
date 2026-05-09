from __future__ import annotations

from app.agents.base import AgentContext, AgentOutput, SpecialistAgent
from app.schemas import AgentName, HandoffTicket, NextAction
from app.tools import get_tool


class HumanHandoffAgent(SpecialistAgent):
    name = AgentName.HUMAN_HANDOFF

    def handle(self, ctx: AgentContext, *, reason: str = "user_requested_human") -> AgentOutput:
        tool = get_tool("create_handoff_ticket")
        summary = ctx.message.strip()[:300] or "(no message)"
        result = tool.invoke(
            {"summary": summary, "reason": reason},
            conversation_id=ctx.conversation_id,
        )

        if not isinstance(result, HandoffTicket):
            return AgentOutput(
                agent=self.name,
                answer="I'm escalating this to a human agent. Someone will be in touch shortly.",
                tools_used=[tool.name],
                next_action=NextAction.ESCALATE,
                confidence=0.7,
            )

        return AgentOutput(
            agent=self.name,
            answer=(
                f"I've opened ticket {result.ticket_id} and routed this to a human agent. "
                "They'll follow up using the contact details on the account."
            ),
            tools_used=[tool.name],
            next_action=NextAction.ESCALATE,
            confidence=0.95,
        )
