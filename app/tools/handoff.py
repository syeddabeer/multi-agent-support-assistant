from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from app.schemas import HandoffTicket
from app.tools.registry import Tool, register

log = logging.getLogger("tools.handoff")


class CreateHandoffTicketInput(BaseModel):
    summary: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=200)


def _create(args: CreateHandoffTicketInput) -> HandoffTicket:
    ticket_id = f"HO-{uuid.uuid4().hex[:8].upper()}"
    created_at = datetime.now(UTC).isoformat(timespec="seconds")
    log.info(
        "handoff_ticket_created",
        extra={"ticket_id": ticket_id, "reason": args.reason},
    )
    return HandoffTicket(
        ticket_id=ticket_id,
        summary=args.summary,
        reason=args.reason,
        created_at=created_at,
    )


create_handoff_ticket = register(
    Tool(
        name="create_handoff_ticket",
        description=(
            "Simulate creating a human handoff ticket for the support queue. "
            "Returns a ticket id and timestamp. Used for escalation; never mutates "
            "customer billing or account state."
        ),
        input_model=CreateHandoffTicketInput,
        output_model=HandoffTicket,
        handler=_create,
        auth="internal_service_account",
        ownership="support-ops-team",
        side_effects=True,
        error_codes=("invalid_input", "internal_error"),
        pii_class="low",
        tags=("write", "escalation"),
    )
)
