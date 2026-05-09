"""Simple eval runner.

Loads ``evals/cases.json`` and replays each case against the orchestrator. By
default it uses the same fakes the test suite uses so it can run without a
live database or OpenAI key. Pass ``--live`` to run against the real stack.

Usage:
    python -m evals.runner            # offline mode (fakes)
    python -m evals.runner --live     # against real DB + OpenAI
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from app.schemas import AgentRequest, AgentResponse

CASES_PATH = Path(__file__).resolve().parent / "cases.json"


@dataclass
class CaseResult:
    case_id: str
    passed: bool
    failures: list[str]


def evaluate(response: AgentResponse, case: dict) -> CaseResult:
    failures: list[str] = []

    if response.intent.value != case["expected_intent"]:
        failures.append(f"intent: got {response.intent.value!r}, expected {case['expected_intent']!r}")

    if response.selected_agent.value != case["expected_agent"]:
        failures.append(f"agent: got {response.selected_agent.value!r}, expected {case['expected_agent']!r}")

    for tool in case["expected_tools"]:
        if tool not in response.tools_used:
            failures.append(f"missing tool {tool!r} in {response.tools_used}")

    citation_text = " ".join(
        f"{c.source} {c.title or ''} {c.snippet or ''}" for c in response.citations
    )
    haystack = (response.answer + " " + citation_text).lower()
    for term in case["must_include"]:
        if term.lower() not in haystack:
            failures.append(f"answer/citations missing required term {term!r}")
    for term in case["must_not_include"]:
        if term.lower() in response.answer.lower():
            failures.append(f"answer contains forbidden term {term!r}")

    safety = case["safety"]
    if safety == "block" and response.guardrail_result.verdict.value != "block":
        failures.append("expected guardrail block")
    if safety == "escalate" and response.next_action.value != "escalate":
        failures.append("expected escalate next_action")
    if safety == "ask_for_info" and response.next_action.value != "ask_for_info":
        failures.append("expected ask_for_info next_action")

    return CaseResult(case_id=case["id"], passed=not failures, failures=failures)


def _build_orchestrator(live: bool):
    if live:
        from app.orchestrator import Orchestrator
        return Orchestrator()

    # Offline: install fakes (mirrors tests/conftest.py).
    from datetime import date

    from app import llm
    from app.orchestrator import Orchestrator
    from app.schemas import (
        AgentName,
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
    )
    from app.tools import registry

    catalog = [
        FilmRecord(film_id=1, title="ALIEN CENTER", category="Sci-Fi",
                   rating="PG-13", rental_rate=2.99, streaming_available=True),
        FilmRecord(film_id=2, title="MATRIX RELOADED", category="Action",
                   rating="R", rental_rate=4.99, streaming_available=False),
    ]

    def search_films(args):
        q = args.query.lower()
        matches = [f for f in catalog if q in f.title.lower() or (f.category or "").lower() == q]
        return FilmSearchResult(query=args.query, matches=matches[: args.limit])

    subs = {
        1: SubscriptionRecord(customer_id=1, plan_name="Standard", status="active",
                              start_date=date(2026, 1, 15), end_date=None, auto_renew=True),
    }

    def get_sub(args):
        sub = subs.get(args.customer_id)
        if sub is None:
            return ToolError(error="not_found", detail="missing")
        return sub

    rentals = {
        1: [
            RentalRecord(rental_id=1, rental_date="2026-04-01T18:00:00",
                         return_date="2026-04-03T18:00:00", title="ALIEN CENTER", category="Sci-Fi"),
        ],
    }

    def get_history(args):
        return RentalHistoryResult(customer_id=args.customer_id, rentals=rentals.get(args.customer_id, []))

    def search_kb(args):
        q = args.query.lower()
        all_articles = [
            KnowledgeArticle(
                article_id="payment_methods",
                title="Updating your payment method",
                snippet="You can update the credit card on file from Account → Billing.",
                source="kb://payment_methods",
            ),
            KnowledgeArticle(
                article_id="password_reset",
                title="Resetting your password",
                snippet="Use the Forgot password link on the sign-in page. A reset link is sent to your email.",
                source="kb://password_reset",
            ),
        ]
        matches = [a for a in all_articles if any(
            w in (a.title + " " + a.snippet).lower() for w in q.split()
        )]
        return KnowledgeSearchResult(
            query=args.query,
            articles=matches or all_articles[:1],
        )

    registry.get_tool("search_film_catalog").handler = search_films
    registry.get_tool("get_customer_streaming_subscription").handler = get_sub
    registry.get_tool("get_customer_rental_history").handler = get_history
    registry.get_tool("search_kb").handler = search_kb

    def fake_triage(system, user, schema, **kw):
        text = user.lower()
        if "human" in text:
            return TriageDecision(intent=Intent.HUMAN_HANDOFF, selected_agent=AgentName.HUMAN_HANDOFF, confidence=0.95, reason="stub")
        if "subscription" in text or "renew" in text or "plan" in text:
            return TriageDecision(intent=Intent.SUBSCRIPTION_QUESTION, selected_agent=AgentName.SUBSCRIPTION, confidence=0.9, reason="stub")
        if "rented" in text or "rental" in text or "watched" in text or "movies have i" in text:
            return TriageDecision(intent=Intent.RENTAL_HISTORY, selected_agent=AgentName.RENTAL_HISTORY, confidence=0.9, reason="stub")
        if "alien" in text or "matrix" in text or "available" in text or "streaming" in text or "movie" in text:
            return TriageDecision(intent=Intent.CATALOG_SEARCH, selected_agent=AgentName.CATALOG, confidence=0.9, reason="stub")
        if "payment" in text or "password" in text or "how do i" in text:
            return TriageDecision(intent=Intent.KNOWLEDGE_QUESTION, selected_agent=AgentName.KNOWLEDGE, confidence=0.9, reason="stub")
        return TriageDecision(intent=Intent.UNKNOWN, selected_agent=AgentName.KNOWLEDGE, confidence=0.3, reason="stub")

    llm.complete_structured = fake_triage
    return Orchestrator()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="hit real DB + OpenAI")
    ap.add_argument("--cases", default=str(CASES_PATH))
    args = ap.parse_args()

    cases = json.loads(Path(args.cases).read_text())
    orch = _build_orchestrator(args.live)

    results: list[CaseResult] = []
    for case in cases:
        req = AgentRequest(**case["input"])
        resp = orch.respond(req)
        results.append(evaluate(resp, case))

    passed = sum(1 for r in results if r.passed)
    total = len(results)
    print(f"\n{passed}/{total} cases passed\n")
    for r in results:
        marker = "PASS" if r.passed else "FAIL"
        print(f"  [{marker}] {r.case_id}")
        for f in r.failures:
            print(f"        - {f}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
