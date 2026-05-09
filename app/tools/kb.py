from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from app.schemas import KnowledgeArticle, KnowledgeSearchResult
from app.tools.registry import Tool, register

KB_DIR = Path(__file__).resolve().parents[1] / "kb"

# Minimum BM25 score for the top hit to be considered an actual answer.
# Below this we treat the query as "not in the KB" and return no articles
# so the agent can offer a graceful "I don't know / want to escalate?" path.
RELEVANCE_FLOOR = 1.0


class SearchKbInput(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=3, ge=1, le=10)


_TOKEN = re.compile(r"[a-z0-9]+")

# Common English stop words. Removed from both the query and the indexed
# documents so they don't dominate the BM25 score.
_STOP_WORDS = frozenset(
    """
    a an the and or but if then so as at by for from in into of on to with
    is are was were be been being am do does did doing have has had having
    i me my we our you your he she it they them this that these those
    not no nor can could should would will may might must shall
    how what when where why which who whom whose
    about above after again all any because before below between both each
    few more most other some such than too very own same just only here there
    """.split()
)


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP_WORDS and len(t) > 1]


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


@lru_cache(maxsize=1)
def _bm25_index() -> tuple[BM25Okapi, list[list[str]]]:
    """Build a BM25 index over the KB. Title is concatenated to the body so
    title hits get rewarded by term frequency naturally.
    """
    docs = _load_articles()
    tokenized = [_tokenize(title + "\n" + body) for _, title, body in docs]
    return BM25Okapi(tokenized), tokenized


def _snippet(body: str, query_tokens: list[str], max_len: int = 240) -> str:
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    body_paragraphs = [p for p in paragraphs if not p.startswith("#")]
    query_set = set(query_tokens)

    for paragraph in body_paragraphs:
        if any(tok in paragraph.lower() for tok in query_set):
            return paragraph[:max_len]

    return (body_paragraphs[0] if body_paragraphs else paragraphs[0])[:max_len]


def _search(args: SearchKbInput) -> KnowledgeSearchResult:
    query_tokens = _tokenize(args.query)
    if not query_tokens:
        return KnowledgeSearchResult(query=args.query, articles=[])

    bm25, _ = _bm25_index()
    docs = _load_articles()
    scores = bm25.get_scores(query_tokens)

    ranked = sorted(
        ((score, idx) for idx, score in enumerate(scores) if score >= RELEVANCE_FLOOR),
        key=lambda x: x[0],
        reverse=True,
    )[: args.limit]

    articles = [
        KnowledgeArticle(
            article_id=docs[idx][0],
            title=docs[idx][1],
            snippet=_snippet(docs[idx][2], query_tokens),
            source=f"kb://{docs[idx][0]}",
        )
        for _, idx in ranked
    ]
    return KnowledgeSearchResult(query=args.query, articles=articles)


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
