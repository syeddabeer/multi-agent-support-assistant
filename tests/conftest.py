"""Shared fixtures.

Tests do not require a live Postgres or OpenAI key. Each fixture replaces the
real implementation with a small in-memory fake so we can exercise routing,
agent logic, guardrails, and the API end-to-end deterministically.
"""
from __future__ import annotations

import os
from datetime import date

import pytest

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://x:x@localhost:5432/x")

from app import llm  # noqa: E402
from app.schemas import (  # noqa: E402
    FilmRecord,
    FilmSearchResult,
    Intent,
    KnowledgeArticle,
    KnowledgeSearchResult,
    RentalHistoryResult,
    RentalRecord,
    SubscriptionRecord,
    ToolError,
    TriageDecision,
    AgentName,
)
from app.tools import registry  # noqa: E402


@pytest.fixture
def fake_films(monkeypatch):
    catalog = [
        FilmRecord(
            film_id=1, title="ALIEN CENTER", category="Sci-Fi",
            rating="PG-13", rental_rate=2.99, streaming_available=True,
        ),
        FilmRecord(
            film_id=2, title="MATRIX RELOADED", category="Action",
            rating="R", rental_rate=4.99, streaming_available=False,
        ),
    ]

    def fake_search(args):
        q = args.query.lower()
        matches = [f for f in catalog if q in f.title.lower() or (f.category or "").lower() == q]
        return FilmSearchResult(query=args.query, matches=matches[: args.limit])

    monkeypatch.setattr(registry.get_tool("search_film_catalog"), "handler", fake_search, raising=False)
    return catalog


@pytest.fixture
def fake_subscriptions(monkeypatch):
    table = {
        1: SubscriptionRecord(
            customer_id=1, plan_name="Standard", status="active",
            start_date=date(2026, 1, 15), end_date=None, auto_renew=True,
        ),
        4: SubscriptionRecord(
            customer_id=4, plan_name="Basic", status="cancelled",
            start_date=date(2025, 6, 1), end_date=date(2026, 2, 1), auto_renew=False,
        ),
    }

    def fake_get(args):
        sub = table.get(args.customer_id)
        if sub is None:
            return ToolError(error="not_found", detail=f"no subscription for {args.customer_id}")
        return sub

    monkeypatch.setattr(
        registry.get_tool("get_customer_streaming_subscription"),
        "handler",
        fake_get,
        raising=False,
    )
    return table


@pytest.fixture
def fake_rentals(monkeypatch):
    table = {
        1: [
            RentalRecord(rental_id=1, rental_date="2026-04-01T18:00:00",
                         return_date="2026-04-03T18:00:00", title="ALIEN CENTER", category="Sci-Fi"),
            RentalRecord(rental_id=2, rental_date="2026-03-21T20:00:00",
                         return_date="2026-03-23T20:00:00", title="MATRIX RELOADED", category="Action"),
        ],
    }

    def fake_get(args):
        rentals = table.get(args.customer_id, [])
        return RentalHistoryResult(customer_id=args.customer_id, rentals=rentals[: args.limit])

    monkeypatch.setattr(
        registry.get_tool("get_customer_rental_history"),
        "handler",
        fake_get,
        raising=False,
    )
    return table


@pytest.fixture
def stub_kb(monkeypatch):
    """The real KB scans markdown files; stub it for predictable tests."""

    def fake_search(args):
        return KnowledgeSearchResult(
            query=args.query,
            articles=[
                KnowledgeArticle(
                    article_id="payment_methods",
                    title="Updating your payment method",
                    snippet="You can update the credit card on file from Account → Billing.",
                    source="kb://payment_methods",
                )
            ],
        )

    monkeypatch.setattr(registry.get_tool("search_kb"), "handler", fake_search, raising=False)


@pytest.fixture
def stub_triage(monkeypatch):
    """Replace the LLM-driven triage with a deterministic keyword classifier."""
    def fake(system, user, schema, **kw):
        text = user.lower()
        if "human" in text or "agent" in text:
            return TriageDecision(intent=Intent.HUMAN_HANDOFF, selected_agent=AgentName.HUMAN_HANDOFF, confidence=0.95, reason="stub")
        if "subscription" in text or "renew" in text or "plan" in text:
            return TriageDecision(intent=Intent.SUBSCRIPTION_QUESTION, selected_agent=AgentName.SUBSCRIPTION, confidence=0.9, reason="stub")
        if "rented" in text or "rental" in text or "watched" in text:
            return TriageDecision(intent=Intent.RENTAL_HISTORY, selected_agent=AgentName.RENTAL_HISTORY, confidence=0.9, reason="stub")
        if "alien" in text or "matrix" in text or "available" in text or "streaming" in text or "movie" in text:
            return TriageDecision(intent=Intent.CATALOG_SEARCH, selected_agent=AgentName.CATALOG, confidence=0.9, reason="stub")
        if "payment" in text or "password" in text or "how do i" in text:
            return TriageDecision(intent=Intent.KNOWLEDGE_QUESTION, selected_agent=AgentName.KNOWLEDGE, confidence=0.9, reason="stub")
        return TriageDecision(intent=Intent.UNKNOWN, selected_agent=AgentName.KNOWLEDGE, confidence=0.3, reason="stub")

    monkeypatch.setattr(llm, "complete_structured", fake)


@pytest.fixture
def stub_synthesis(monkeypatch):
    """Replace the LLM synthesis used by KnowledgeAgent with a deterministic
    extractor so tests stay offline. The fake answer echoes the first article
    title/snippet plus a citation so existing assertions on KB tests still hold.
    """
    def fake(system, user, **kw):
        # Find the first "[kb://..." source in the prompt and cite it.
        import re as _re
        m = _re.search(r"\[(kb://[^\]]+)\]\s+(.+?)\n(.+)", user)
        if not m:
            return "I couldn't find that in our knowledge base."
        source, title, snippet = m.group(1), m.group(2), m.group(3)
        return f"{title}: {snippet[:160]} [{source}]"

    monkeypatch.setattr(llm, "complete_text", fake)


@pytest.fixture
def orchestrator(stub_triage, stub_synthesis, fake_films, fake_subscriptions, fake_rentals, stub_kb):
    from app.orchestrator import Orchestrator
    return Orchestrator()
