"""GET /recommendations: load, rank, optionally rerank, format."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np

from app.config import settings
from app.core.metadata import NOT_OFFERED, published_year
from app.recommender import lexical, ranking
from app.recommender.embedder import embedder
from app.recommender.learned.engine import engine
from app.recommender.llm import reranker
from app.recommender.vectors import vectors_for

logger = logging.getLogger(__name__)

LLM_POOL = 12
MIN_SHARE = 10  # percent of readers below which "also loved" says little

Kind = Literal["all", "books", "comics"]


async def recommend(
    db, user_id: str, limit: int, kind: Kind = "all"
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Return the response body and the shelf it was based on.

    Titles the learned models know are ranked by them. The rest of the shelf (a new release, a
    book typed in by hand) goes to the content ranker, and each part gets its share of the picks.
    """
    shelf = await _load_shelf(db, user_id)
    if not shelf:
        return {"engine": engine_name(), "recommendations": []}, []

    recent = shelf[: settings.RECOMMENDER_SHELF_LIMIT]
    use_llm = reranker.enabled
    wanted = max(limit, LLM_POOL) if use_llm else limit
    places = await asyncio.to_thread(lambda: [engine.place(book) for book in recent])
    weights = np.array([ranking.STATUS_WEIGHT.get(book.get("status") or "", 0.5) for book in recent])

    name = ""
    parts: List[Tuple[float, List[ranking.Pick]]] = []
    for series in (False, True):
        share = sum(w for w, place in zip(weights, places, strict=True) if place and place.is_series == series)
        if kind != "all":  # one medium was asked for, so everything known counts towards it
            share = sum(w for w, place in zip(weights, places, strict=True) if place) if _wants(kind, series) else 0
        if share:
            picks = await _learned(db, shelf, recent, places, weights, series, wanted)
            if picks:
                parts.append((share, picks))
                name = "learned"

    unknown = [i for i, place in enumerate(places) if place is None and _fits(recent[i], kind)]
    if unknown or not parts:
        rest = [recent[i] for i in unknown] or recent
        picks, used = await _by_content(db, shelf, rest, wanted, kind)
        if picks:
            parts.append((float(weights[unknown].sum()) or 1.0, picks))
        name = name or used

    picks = ranking.share_out(parts, wanted)
    if use_llm and len(picks) > 1:
        order = await reranker.order(recent, [pick.book for pick in picks])
        if order:
            name = "llm"
            position = {book_id: i for i, book_id in enumerate(order)}
            picks.sort(key=lambda pick: position[pick.book["_id"]])
    return {"engine": name, "recommendations": [_card(pick) for pick in picks[:limit]]}, shelf


def engine_name() -> str:
    return "learned" if engine.ready else "local" if embedder.ready else "lexical"


def _wants(kind: Kind, series: bool) -> bool:
    return kind == ("comics" if series else "books")


def _fits(book: Dict[str, Any], kind: Kind) -> bool:
    return kind == "all" or bool(book.get("is_webnovel")) == (kind == "comics")


async def _learned(db, shelf, recent, places, weights, series: bool, wanted: int) -> List[ranking.Pick]:
    # Some will turn out to be owned in another edition or over the author limit, so ask for spares.
    found = await asyncio.to_thread(engine.suggest, places, weights, series, 5 * wanted + len(shelf))
    documents = {
        book["_id"]: book
        async for book in db.global_book_metadata.find({"_id": {"$in": [item.id for item in found]}})
    }
    new = {
        book["_id"]
        for book in ranking.eligible(shelf, list(documents.values()), any_medium=True)
    }
    picks = []
    for item in found:
        if item.id not in new:
            continue
        rows = [recent[i] for i in item.rows]
        if item.reader_share and item.reader_share >= MIN_SHARE:
            picks.append(ranking.from_readers(documents[item.id], rows[int(np.argmax(item.links))], item.reader_share))
        else:
            picks.append(ranking.explain(documents[item.id], item.links, rows, basis=""))
    return picks


async def _by_content(db, shelf, rest, wanted: int, kind: Kind) -> Tuple[List[ranking.Pick], str]:
    """The ranker that needs nothing but a description: embeddings and shared terms."""
    used = "local" if embedder.ready else "lexical"
    loaded = [book for book in await _load_candidates(db, shelf) if _fits(book, kind)]
    candidates = await asyncio.to_thread(ranking.eligible, shelf, loaded)
    vectors: Optional[np.ndarray] = None
    if embedder.ready and candidates:
        try:
            # Shelf first: those vectors matter to every score.
            vectors = await vectors_for(db, [*rest, *candidates], settings.RECOMMENDER_EMBED_PER_REQUEST)
        except Exception as exc:
            logger.warning("Embedding failed, using the lexical ranker: %s", exc)
            used = "lexical"
    return await asyncio.to_thread(rank, rest, candidates, vectors, wanted), used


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
    # The library is ranked by the learned models; its entries have no description to compare.
    visible = {"source": {"$nin": [*NOT_OFFERED, "library"]}}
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
        "kind": book.get("kind") or "book",
        "chapters": book.get("chapters"),
        "volumes": book.get("volumes"),
        "why": pick.why,
        "because_of": [{"book_id": b["_id"], "title": b.get("title")} for b in pick.because_of],
        "shared_themes": pick.shared_themes,
    }
