from __future__ import annotations

from app.agents.base import AgentContext, AgentOutput, SpecialistAgent
from app.schemas import AgentName, NextAction, RentalHistoryResult, ToolError
from app.tools import get_tool


class RentalHistoryAgent(SpecialistAgent):
    name = AgentName.RENTAL_HISTORY

    def handle(self, ctx: AgentContext) -> AgentOutput:
        if ctx.customer_id is None:
            return AgentOutput(
                agent=self.name,
                answer=(
                    "I'd need to know which account to look up before I can pull "
                    "rental history. Could you share your customer id?"
                ),
                next_action=NextAction.ASK_FOR_INFO,
                confidence=0.95,
            )

        tool = get_tool("get_customer_rental_history")
        result = tool.invoke(
            {"customer_id": ctx.customer_id, "limit": 5},
            conversation_id=ctx.conversation_id,
        )

        if isinstance(result, ToolError):
            return AgentOutput(
                agent=self.name,
                answer="I couldn't fetch your rental history right now. Please try again shortly.",
                tools_used=[tool.name],
                confidence=0.4,
            )

        assert isinstance(result, RentalHistoryResult)
        if not result.rentals:
            return AgentOutput(
                agent=self.name,
                answer="I don't see any rentals on this account yet.",
                tools_used=[tool.name],
                confidence=0.85,
            )

        items = "; ".join(
            f"\"{r.title}\" ({r.category or 'unspecified'}) on {r.rental_date[:10]}"
            for r in result.rentals
        )
        return AgentOutput(
            agent=self.name,
            answer=f"Your most recent rentals: {items}.",
            tools_used=[tool.name],
            confidence=0.9,
        )
