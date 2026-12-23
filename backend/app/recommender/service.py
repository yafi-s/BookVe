"""GET /recommendations: load, rank, optionally rerank, format."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.config import settings
from app.core.metadata import published_year
from app.recommender import lexical, ranking
from app.recommender.embedder import embedder
from app.recommender.llm import reranker
from app.recommender.vectors import vectors_for

logger = logging.getLogger(__name__)

LLM_POOL = 12


async def recommend(db, user_id: str, limit: int) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Return the response body and the shelf it was based on."""
    shelf = await _load_shelf(db, user_id)
    engine = "local" if embedder.ready else "lexical"
    if not shelf:
        return {"engine": engine, "recommendations": []}, []

    candidates = await asyncio.to_thread(ranking.eligible, shelf, await _load_candidates(db, shelf))
    recent = shelf[: settings.RECOMMENDER_SHELF_LIMIT]
    vectors: Optional[np.ndarray] = None
    if embedder.ready and candidates:
        try:
            # Shelf first: those vectors matter to every score.
            vectors = await vectors_for(db, [*recent, *candidates], settings.RECOMMENDER_EMBED_PER_REQUEST)
        except Exception as exc:
            logger.warning("Embedding failed, using the lexical ranker: %s", exc)
            engine = "lexical"

    use_llm = reranker.enabled
    wanted = max(limit, LLM_POOL) if use_llm else limit
    picks = await asyncio.to_thread(rank, recent, candidates, vectors, wanted)

    if use_llm and len(picks) > 1:
        order = await reranker.order(recent, [pick.book for pick in picks])
        if order:
            engine = "llm"
            position = {book_id: i for i, book_id in enumerate(order)}
            picks.sort(key=lambda pick: position[pick.book["_id"]])
    return {"engine": engine, "recommendations": [_card(pick) for pick in picks[:limit]]}, shelf


def rank(
    shelf: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    vectors: Optional[np.ndarray],
    limit: int,
    split_tastes: bool = True,
) -> List[ranking.Pick]:
    """CPU only. ``vectors`` holds the shelf rows, then the candidate rows."""
    if not candidates:
        return []
    split = len(shelf)
    semantic = None if vectors is None else vectors[:split] @ vectors[split:].T
    evidence = ranking.blend(lexical.similarity(shelf, candidates), semantic)

    def pairwise(pool: List[int]) -> np.ndarray:
        books = [candidates[i] for i in pool]
        between = lexical.similarity(books, books)
        if vectors is not None:
            rows = np.nan_to_num(vectors[split:][pool])
            between = (between + rows @ rows.T) / 2
        return between

    picks = []
    for i, rows in ranking.choose(shelf, candidates, evidence, pairwise, limit, split_tastes):
        # The reason comes from the taste the book was picked for.
        picks.append(ranking.explain(candidates[i], evidence[rows, i], [shelf[row] for row in rows]))
    return picks


async def _load_shelf(db, user_id: str) -> List[Dict[str, Any]]:
    """The reader's books with metadata and status, most recently touched first. Two queries."""
    rows = (
        await db.user_books.find({"user_id": user_id}, {"book_ref_id": 1, "status": 1})
        .sort("last_updated", -1)
        .to_list(length=None)
    )
    status = {row["book_ref_id"]: row.get("status") for row in rows}
    found = await db.global_book_metadata.find({"_id": {"$in": list(status)}}).to_list(length=None)
    books = {book["_id"]: book for book in found}
    # A webnovel's own publication status lives under the same name; the reader's replaces it.
    return [{**books[i], "status": state} for i, state in status.items() if i in books]


async def _load_candidates(db, shelf: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Books by the shelf's authors or in its genres first, then the most recently refreshed."""
    limit = settings.RECOMMENDER_CANDIDATE_LIMIT
    owned = [book["_id"] for book in shelf]
    authors = sorted({book["author"] for book in shelf if book.get("author")})
    categories = sorted({c for book in shelf for c in book.get("categories") or []})
    visible = {"source": {"$ne": "manual"}}
    related = await db.global_book_metadata.find(
        {
            "$or": [{"author": {"$in": authors}}, {"categories": {"$in": categories}}],
            "_id": {"$nin": owned},
            **visible,
        }
    ).limit(limit).to_list(length=None)
    if len(related) < limit:
        seen = owned + [book["_id"] for book in related]
        related += (
            await db.global_book_metadata.find({"_id": {"$nin": seen}, **visible})
            .sort("last_api_update", -1)
            .limit(limit - len(related))
            .to_list(length=None)
        )
    return related


def _card(pick: ranking.Pick) -> Dict[str, Any]:
    book = pick.book
    return {
        "id": book["_id"],
        "title": book.get("title"),
        "author": book.get("author"),
        "total_pages": book.get("total_pages") or 0,
        "published_year": published_year(book),
        "categories": book.get("categories") or [],
        "cover_image_url": book.get("cover_image_url"),
        "description": book.get("description"),
        "why": pick.why,
        "because_of": [{"book_id": b["_id"], "title": b.get("title")} for b in pick.because_of],
        "shared_themes": pick.shared_themes,
    }
