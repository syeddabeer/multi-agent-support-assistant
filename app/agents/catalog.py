from __future__ import annotations

import re

from app.agents.base import AgentContext, AgentOutput, SpecialistAgent
from app.schemas import AgentName, FilmSearchResult, NextAction, ToolError
from app.tools import get_tool

_QUOTED = re.compile(r'"([^"]{2,})"')
_AVAILABLE_FOR = re.compile(r"\bis\s+([A-Z][\w\s'-]{2,40})\s+available", re.I)


def _candidate_query(message: str) -> str:
    if m := _QUOTED.search(message):
        return m.group(1)
    if m := _AVAILABLE_FOR.search(message):
        return m.group(1).strip()
    # Fall back to title-cased nouns; otherwise the whole message.
    title_words = re.findall(r"\b[A-Z][\w'-]{1,}\b", message)
    if title_words:
        return " ".join(title_words[-3:])
    return message[:60]


class CatalogAgent(SpecialistAgent):
    name = AgentName.CATALOG

    def handle(self, ctx: AgentContext) -> AgentOutput:
        query = _candidate_query(ctx.message)
        tool = get_tool("search_film_catalog")
        result = tool.invoke({"query": query, "limit": 5}, conversation_id=ctx.conversation_id)

        if isinstance(result, ToolError):
            return AgentOutput(
                agent=self.name,
                answer="I couldn't search the catalog right now. Please try again in a moment.",
                tools_used=[tool.name],
                confidence=0.4,
            )

        assert isinstance(result, FilmSearchResult)
        if not result.matches:
            return AgentOutput(
                agent=self.name,
                answer=(
                    f"I couldn't find any titles matching \"{query}\" in the catalog. "
                    "Could you confirm the title or try a different spelling?"
                ),
                tools_used=[tool.name],
                next_action=NextAction.ASK_FOR_INFO,
                confidence=0.5,
            )

        first = result.matches[0]
        availability = "available for streaming" if first.streaming_available else "not currently available for streaming"
        category = first.category or "uncategorized"
        answer_lines = [
            f"\"{first.title}\" ({category}, rated {first.rating}) is {availability}.",
            f"Rental rate is ${first.rental_rate:.2f}.",
        ]
        if len(result.matches) > 1:
            others = ", ".join(f"\"{m.title}\"" for m in result.matches[1:4])
            answer_lines.append(f"Other close matches: {others}.")

        return AgentOutput(
            agent=self.name,
            answer=" ".join(answer_lines),
            tools_used=[tool.name],
            confidence=0.85,
        )
