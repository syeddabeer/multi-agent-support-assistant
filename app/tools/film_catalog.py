from pydantic import BaseModel, Field
from sqlalchemy import text

from app.db import session_scope
from app.schemas import FilmRecord, FilmSearchResult
from app.tools.registry import Tool, register


class SearchFilmCatalogInput(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="Free-text title or category match")
    limit: int = Field(default=5, ge=1, le=20)


_SEARCH_SQL = text(
    """
    WITH categorized AS (
        SELECT
            f.film_id,
            f.title,
            string_agg(c.name, ', ' ORDER BY c.name) AS category,
            f.rating::text AS rating,
            f.rental_rate::float AS rental_rate,
            f.streaming_available
        FROM film f
        LEFT JOIN film_category fc ON fc.film_id = f.film_id
        LEFT JOIN category c       ON c.category_id = fc.category_id
        WHERE f.title ILIKE :pattern
           OR c.name  ILIKE :pattern
        GROUP BY f.film_id
    )
    SELECT * FROM categorized
    ORDER BY title
    LIMIT :limit
    """
)


def _search(args: SearchFilmCatalogInput) -> FilmSearchResult:
    pattern = f"%{args.query.strip()}%"
    with session_scope() as s:
        rows = s.execute(_SEARCH_SQL, {"pattern": pattern, "limit": args.limit}).mappings().all()
    matches = [FilmRecord(**dict(row)) for row in rows]
    return FilmSearchResult(query=args.query, matches=matches)


search_film_catalog = register(
    Tool(
        name="search_film_catalog",
        description=(
            "Search the film catalog by title or category. Returns title, category, "
            "MPAA rating, rental rate, and whether the title is available for streaming."
        ),
        input_model=SearchFilmCatalogInput,
        output_model=FilmSearchResult,
        handler=_search,
        auth="internal_service_account",
        ownership="catalog-team",
        error_codes=("invalid_input", "internal_error"),
        pii_class="none",
        tags=("read", "catalog"),
    )
)
