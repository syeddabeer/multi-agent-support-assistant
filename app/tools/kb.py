from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from app.schemas import KnowledgeArticle, KnowledgeSearchResult
from app.tools.registry import Tool, register

KB_DIR = Path(__file__).resolve().parents[1] / "kb"


class SearchKbInput(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=3, ge=1, le=10)


@lru_cache(maxsize=1)
def _load_articles() -> list[tuple[str, str, str]]:
    """Returns [(article_id, title, body)]. Title comes from the first H1."""
    articles: list[tuple[str, str, str]] = []
    for path in sorted(KB_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        title = match.group(1).strip() if match else path.stem
        articles.append((path.stem, title, text))
    return articles


_TOKEN = re.compile(r"[a-z0-9]{2,}")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def _snippet(body: str, query_tokens: set[str], max_len: int = 240) -> str:
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    body_paragraphs = [p for p in paragraphs if not p.startswith("#")]

    for paragraph in body_paragraphs:
        if any(tok in paragraph.lower() for tok in query_tokens):
            return paragraph[:max_len]

    return (body_paragraphs[0] if body_paragraphs else paragraphs[0])[:max_len]


def _search(args: SearchKbInput) -> KnowledgeSearchResult:
    query_tokens = _tokens(args.query)
    scored: list[tuple[int, KnowledgeArticle]] = []
    for article_id, title, body in _load_articles():
        body_tokens = _tokens(title + "\n" + body)
        overlap = len(query_tokens & body_tokens)
        if overlap == 0:
            continue
        scored.append(
            (
                overlap,
                KnowledgeArticle(
                    article_id=article_id,
                    title=title,
                    snippet=_snippet(body, query_tokens),
                    source=f"kb://{article_id}",
                ),
            )
        )
    scored.sort(key=lambda x: x[0], reverse=True)
    return KnowledgeSearchResult(
        query=args.query,
        articles=[art for _, art in scored[: args.limit]],
    )


search_kb = register(
    Tool(
        name="search_kb",
        description=(
            "Search the local support knowledge base for articles matching a query. "
            "Returns up to N articles with titles, snippets, and a source URI."
        ),
        input_model=SearchKbInput,
        output_model=KnowledgeSearchResult,
        handler=_search,
        auth="public",
        ownership="support-content-team",
        error_codes=("invalid_input", "internal_error"),
        pii_class="none",
        tags=("read", "knowledge"),
    )
)
