from pydantic import BaseModel, Field
from sqlalchemy import text

from app.db import session_scope
from app.schemas import SubscriptionRecord, ToolError
from app.tools.registry import Tool, register


class GetSubscriptionInput(BaseModel):
    customer_id: int = Field(ge=1)


_SQL = text(
    """
    SELECT customer_id, plan_name, status::text AS status,
           start_date, end_date, auto_renew
    FROM streaming_subscription
    WHERE customer_id = :customer_id
    """
)


def _get(args: GetSubscriptionInput) -> SubscriptionRecord | ToolError:
    with session_scope() as s:
        row = s.execute(_SQL, {"customer_id": args.customer_id}).mappings().first()
    if row is None:
        return ToolError(error="not_found", detail=f"no subscription for customer {args.customer_id}")
    return SubscriptionRecord(**dict(row))


get_customer_streaming_subscription = register(
    Tool(
        name="get_customer_streaming_subscription",
        description=(
            "Return the active streaming subscription for a customer: plan, status, "
            "start date, end date, and auto-renew flag. Returns not_found if absent."
        ),
        input_model=GetSubscriptionInput,
        output_model=SubscriptionRecord,
        handler=_get,
        auth="internal_service_account",
        ownership="billing-team",
        error_codes=("invalid_input", "not_found", "internal_error"),
        pii_class="medium",
        tags=("read", "subscription", "customer"),
    )
)
