from __future__ import annotations

from abc import ABC, abstractmethod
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


class SpecialistAgent(ABC):
    """Abstract base for all specialist agents.

    Subclasses MUST set the class-level ``name`` attribute to an ``AgentName``
    and implement ``handle``. ``__init_subclass__`` enforces this at class
    creation time so misconfigured agents fail fast on import rather than at
    request time.
    """

    name: AgentName

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        # Allow intermediate abstract subclasses (still have abstract methods)
        # to skip the name check.
        if getattr(cls, "__abstractmethods__", None):
            return
        name = cls.__dict__.get("name", getattr(cls, "name", None))
        if not isinstance(name, AgentName):
            raise TypeError(
                f"{cls.__name__} must set class attribute 'name' to an AgentName, "
                f"got {name!r}"
            )

    @abstractmethod
    def handle(self, ctx: AgentContext) -> AgentOutput:
        """Process a request and return an ``AgentOutput``."""
