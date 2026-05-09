from datetime import date
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Intent(str, Enum):
    CATALOG_SEARCH = "catalog_search"
    SUBSCRIPTION_QUESTION = "subscription_question"
    RENTAL_HISTORY = "rental_history"
    KNOWLEDGE_QUESTION = "knowledge_question"
    HUMAN_HANDOFF = "human_handoff"
    UNKNOWN = "unknown"


class AgentName(str, Enum):
    TRIAGE = "TriageAgent"
    CATALOG = "CatalogAgent"
    SUBSCRIPTION = "SubscriptionAgent"
    RENTAL_HISTORY = "RentalHistoryAgent"
    KNOWLEDGE = "KnowledgeAgent"
    HUMAN_HANDOFF = "HumanHandoffAgent"


class NextAction(str, Enum):
    NONE = "none"
    ESCALATE = "escalate"
    ASK_FOR_INFO = "ask_for_info"
    CLARIFY = "clarify"


class GuardrailVerdict(str, Enum):
    PASS = "pass"
    BLOCK = "block"
    REWRITE = "rewrite"


class AgentRequest(BaseModel):
    customer_id: int | None = None
    conversation_id: str
    message: str = Field(min_length=1, max_length=2000)


class Citation(BaseModel):
    source: str
    title: str | None = None
    snippet: str | None = None


class GuardrailResult(BaseModel):
    verdict: GuardrailVerdict
    reasons: list[str] = Field(default_factory=list)


class AgentResponse(BaseModel):
    conversation_id: str
    intent: Intent
    selected_agent: AgentName
    answer: str
    confidence: float = Field(ge=0.0, le=1.0)
    tools_used: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    next_action: NextAction = NextAction.NONE
    guardrail_result: GuardrailResult


class TriageDecision(BaseModel):
    intent: Intent
    selected_agent: AgentName
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


class FilmRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    film_id: int
    title: str
    category: str | None = None
    rating: str | None = None
    rental_rate: float
    streaming_available: bool


class FilmSearchResult(BaseModel):
    query: str
    matches: list[FilmRecord]


class SubscriptionRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    customer_id: int
    plan_name: str
    status: Literal["active", "paused", "cancelled", "past_due"]
    start_date: date
    end_date: date | None
    auto_renew: bool


class RentalRecord(BaseModel):
    rental_id: int
    rental_date: str
    return_date: str | None
    title: str
    category: str | None


class RentalHistoryResult(BaseModel):
    customer_id: int
    rentals: list[RentalRecord]


class KnowledgeArticle(BaseModel):
    article_id: str
    title: str
    snippet: str
    source: str


class KnowledgeSearchResult(BaseModel):
    query: str
    articles: list[KnowledgeArticle]


class HandoffTicket(BaseModel):
    ticket_id: str
    summary: str
    reason: str
    created_at: str


class ToolError(BaseModel):
    error: str
    detail: str | None = None


ToolResult = (
    FilmSearchResult
    | SubscriptionRecord
    | RentalHistoryResult
    | KnowledgeSearchResult
    | HandoffTicket
    | ToolError
)


class ToolCallLog(BaseModel):
    conversation_id: str
    tool_name: str
    status: Literal["ok", "error"]
    latency_ms: int
    error: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
