from __future__ import annotations

from app.agents.base import AgentContext, AgentOutput, SpecialistAgent
from app.schemas import AgentName, Citation, KnowledgeSearchResult, ToolError
from app.tools import get_tool


class KnowledgeAgent(SpecialistAgent):
    name = AgentName.KNOWLEDGE

    def handle(self, ctx: AgentContext) -> AgentOutput:
        tool = get_tool("search_kb")
        result = tool.invoke(
            {"query": ctx.message, "limit": 3},
            conversation_id=ctx.conversation_id,
        )

        if isinstance(result, ToolError) or not isinstance(result, KnowledgeSearchResult):
            return AgentOutput(
                agent=self.name,
                answer="I couldn't reach the support knowledge base right now. Please try again shortly.",
                tools_used=[tool.name],
                confidence=0.4,
            )

        if not result.articles:
            return AgentOutput(
                agent=self.name,
                answer=(
                    "I couldn't find an answer to that in our knowledge base. "
                    "Could you rephrase the question, or would you like me to escalate it?"
                ),
                tools_used=[tool.name],
                confidence=0.5,
            )

        top = result.articles[0]
        body = f"{top.title}: {top.snippet}"
        citations = [
            Citation(source=a.source, title=a.title, snippet=a.snippet)
            for a in result.articles
        ]
        return AgentOutput(
            agent=self.name,
            answer=body,
            tools_used=[tool.name],
            citations=citations,
            confidence=0.85,
        )
