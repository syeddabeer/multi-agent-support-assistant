from pydantic import BaseModel, Field
from sqlalchemy import text

from app.db import session_scope
from app.schemas import RentalHistoryResult, RentalRecord
from app.tools.registry import Tool, register


class GetRentalHistoryInput(BaseModel):
    customer_id: int = Field(ge=1)
    limit: int = Field(default=5, ge=1, le=25)


_SQL = text(
    """
    SELECT
        r.rental_id,
        to_char(r.rental_date, 'YYYY-MM-DD"T"HH24:MI:SS') AS rental_date,
        to_char(r.return_date, 'YYYY-MM-DD"T"HH24:MI:SS') AS return_date,
        f.title,
        (
            SELECT string_agg(c.name, ', ' ORDER BY c.name)
            FROM film_category fc
            JOIN category c ON c.category_id = fc.category_id
            WHERE fc.film_id = f.film_id
        ) AS category
    FROM rental r
    JOIN inventory i ON i.inventory_id = r.inventory_id
    JOIN film f      ON f.film_id      = i.film_id
    WHERE r.customer_id = :customer_id
    ORDER BY r.rental_date DESC
    LIMIT :limit
    """
)


def _get(args: GetRentalHistoryInput) -> RentalHistoryResult:
    with session_scope() as s:
        rows = s.execute(
            _SQL, {"customer_id": args.customer_id, "limit": args.limit}
        ).mappings().all()
    rentals = [RentalRecord(**dict(row)) for row in rows]
    return RentalHistoryResult(customer_id=args.customer_id, rentals=rentals)


get_customer_rental_history = register(
    Tool(
        name="get_customer_rental_history",
        description=(
            "Return the most recent rentals for a customer, including title, category, "
            "rental date and return date."
        ),
        input_model=GetRentalHistoryInput,
        output_model=RentalHistoryResult,
        handler=_get,
        auth="internal_service_account",
        ownership="rentals-team",
        error_codes=("invalid_input", "internal_error"),
        pii_class="medium",
        tags=("read", "rentals", "customer"),
    )
)
