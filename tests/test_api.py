from fastapi.testclient import TestClient

from app import main as main_module
from app.main import app


def test_agent_respond_returns_required_fields(monkeypatch, orchestrator):
    # TestClient without `with` skips lifespan, so we wire the orchestrator
    # ourselves rather than letting the real one start up against a live DB.
    monkeypatch.setattr(main_module, "orchestrator", orchestrator)
    client = TestClient(app)
    resp = client.post(
        "/agent/respond",
        json={
            "customer_id": 1,
            "conversation_id": "conv_001",
            "message": "Is Alien available for streaming?",
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    for field in (
        "conversation_id", "intent", "selected_agent", "answer",
        "confidence", "tools_used", "citations", "next_action", "guardrail_result",
    ):
        assert field in body, f"missing {field}"
    assert body["intent"] == "catalog_search"
    assert body["selected_agent"] == "CatalogAgent"
    assert "search_film_catalog" in body["tools_used"]
    assert "stream" in body["answer"].lower()


def test_health():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}


def test_validation_error_on_empty_message():
    client = TestClient(app)
    resp = client.post(
        "/agent/respond",
        json={"customer_id": 1, "conversation_id": "x", "message": ""},
    )
    assert resp.status_code == 422
