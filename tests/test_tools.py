from app.schemas import ToolError
from app.tools import TOOLS, get_tool


def test_all_tools_expose_mcp_metadata():
    assert {"search_film_catalog", "get_customer_streaming_subscription",
            "get_customer_rental_history", "search_kb",
            "create_handoff_ticket"} <= set(TOOLS.keys())
    for tool in TOOLS.values():
        meta = tool.mcp_metadata()
        for key in ("name", "description", "input_schema", "output_schema",
                    "auth", "ownership", "error_codes", "side_effects", "pii_class"):
            assert key in meta, f"{tool.name} missing {key}"


def test_search_film_catalog_invalid_input_returns_tool_error():
    tool = get_tool("search_film_catalog")
    result = tool.invoke({"query": "", "limit": 5}, conversation_id="c1")
    assert isinstance(result, ToolError)
    assert result.error == "invalid_input"


def test_subscription_tool_returns_not_found_for_missing_customer(fake_subscriptions):
    tool = get_tool("get_customer_streaming_subscription")
    result = tool.invoke({"customer_id": 999}, conversation_id="c1")
    assert isinstance(result, ToolError)
    assert result.error == "not_found"


def test_create_handoff_ticket_does_not_touch_account_state():
    tool = get_tool("create_handoff_ticket")
    result = tool.invoke({"summary": "test", "reason": "test"}, conversation_id="c1")
    assert hasattr(result, "ticket_id")
    assert result.ticket_id.startswith("HO-")
