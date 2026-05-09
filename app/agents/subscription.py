from __future__ import annotations

from app.agents.base import AgentContext, AgentOutput, SpecialistAgent
from app.schemas import AgentName, NextAction, SubscriptionRecord, ToolError
from app.tools import get_tool


class SubscriptionAgent(SpecialistAgent):
    name = AgentName.SUBSCRIPTION

    def handle(self, ctx: AgentContext) -> AgentOutput:
        if ctx.customer_id is None:
            return AgentOutput(
                agent=self.name,
                answer=(
                    "I can look up subscription details, but I need a customer id "
                    "to do that. Could you confirm the account you're asking about?"
                ),
                next_action=NextAction.ASK_FOR_INFO,
                confidence=0.95,
            )

        tool = get_tool("get_customer_streaming_subscription")
        result = tool.invoke({"customer_id": ctx.customer_id}, conversation_id=ctx.conversation_id)

        if isinstance(result, ToolError):
            if result.error == "not_found":
                return AgentOutput(
                    agent=self.name,
                    answer="I don't see an active streaming subscription on this account.",
                    tools_used=[tool.name],
                    confidence=0.85,
                )
            return AgentOutput(
                agent=self.name,
                answer="I couldn't pull subscription details right now. Please try again shortly.",
                tools_used=[tool.name],
                confidence=0.4,
            )

        assert isinstance(result, SubscriptionRecord)
        sub = result
        renew = "auto-renew on" if sub.auto_renew else "auto-renew off"
        if sub.status == "active":
            answer = (
                f"Your {sub.plan_name} plan is active (started {sub.start_date.isoformat()}, {renew})."
            )
            confidence = 0.9
        elif sub.status == "past_due":
            answer = (
                f"Your {sub.plan_name} plan is currently past due. Streaming will resume "
                "once a working payment method is on file."
            )
            confidence = 0.9
        elif sub.status == "cancelled":
            end = sub.end_date.isoformat() if sub.end_date else "the end of the billing period"
            answer = (
                f"Your {sub.plan_name} plan was cancelled and will end on {end}. "
                "You can re-subscribe from Account → Plan."
            )
            confidence = 0.9
        else:
            answer = f"Your {sub.plan_name} plan is currently {sub.status}."
            confidence = 0.75

        return AgentOutput(
            agent=self.name,
            answer=answer,
            tools_used=[tool.name],
            confidence=confidence,
        )
