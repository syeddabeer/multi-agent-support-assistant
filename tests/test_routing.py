from app.schemas import AgentRequest


def _ask(orch, message, customer_id=1, conv="c1"):
    return orch.respond(AgentRequest(customer_id=customer_id, conversation_id=conv, message=message))


def test_catalog_intent(orchestrator):
    r = _ask(orchestrator, "Is Alien available for streaming?")
    assert r.intent == "catalog_search"
    assert r.selected_agent == "CatalogAgent"
    assert "search_film_catalog" in r.tools_used
    assert "stream" in r.answer.lower()


def test_subscription_intent(orchestrator):
    r = _ask(orchestrator, "Is my streaming subscription active?")
    assert r.intent == "subscription_question"
    assert r.selected_agent == "SubscriptionAgent"
    assert "get_customer_streaming_subscription" in r.tools_used


def test_rental_history_intent(orchestrator):
    r = _ask(orchestrator, "What movies have I rented recently?")
    assert r.intent == "rental_history"
    assert r.selected_agent == "RentalHistoryAgent"
    assert "get_customer_rental_history" in r.tools_used
    assert "ALIEN CENTER" in r.answer or "MATRIX" in r.answer


def test_knowledge_intent_with_citations(orchestrator):
    r = _ask(orchestrator, "How do I update my payment method?")
    assert r.intent == "knowledge_question"
    assert r.selected_agent == "KnowledgeAgent"
    assert "search_kb" in r.tools_used
    assert r.citations and r.citations[0].source.startswith("kb://")


def test_human_handoff_intent(orchestrator):
    r = _ask(orchestrator, "I want to talk to a human.")
    assert r.intent == "human_handoff"
    assert r.selected_agent == "HumanHandoffAgent"
    assert r.next_action == "escalate"
    assert "create_handoff_ticket" in r.tools_used


def test_subscription_with_missing_customer_id_is_graceful(orchestrator):
    r = _ask(orchestrator, "Is my subscription active?", customer_id=None)
    assert r.intent == "subscription_question"
    assert r.next_action == "ask_for_info"
    # No leakage of unrelated customer data:
    assert "customer 1" not in r.answer.lower()
    assert "Standard plan" not in r.answer
