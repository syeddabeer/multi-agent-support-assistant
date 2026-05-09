from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas import AgentName, Citation, NextAction


@dataclass
class AgentContext:
    conversation_id: str
    customer_id: int | None
    message: str


@dataclass
class AgentOutput:
    agent: AgentName
    answer: str
    tools_used: list[str] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    next_action: NextAction = NextAction.NONE
    confidence: float = 0.8


class SpecialistAgent:
    name: AgentName

    def handle(self, ctx: AgentContext) -> AgentOutput:
        raise NotImplementedError
