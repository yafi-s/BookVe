"""Shape, freshness and storage of book metadata."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

from pymongo import UpdateOne

from app.config import settings

# Never offered to anyone: what one reader typed in by hand, and what earlier versions cached from
# AniList, whose terms rule out reading trackers. Both stay on the shelves they are already on.
NOT_OFFERED = ["manual", "anilist"]
FIELDS = (
    "title", "author", "total_pages", "cover_image_url", "description", "published_date", "publisher",
    "categories", "is_webnovel", "rating", "status", "source",
)


def published_year(book: Dict[str, Any]) -> Optional[int]:
    if book.get("published_year"):
        return book["published_year"]
    match = re.match(r"\d{4}", str(book.get("published_date") or ""))
    return int(match.group()) if match else None


def _medium(book: Dict[str, Any]) -> Dict[str, Any]:
    return {"kind": book.get("kind") or "book", "chapters": book.get("chapters"), "volumes": book.get("volumes")}


def is_fresh(book: Dict[str, Any]) -> bool:
    if book.get("source") in ("seed", "library", "manual"):
        return True  # there is no upstream to refresh these from
    age = datetime.utcnow() - (book.get("last_api_update") or datetime.min)
    return age < timedelta(days=book.get("ttl_days") or settings.CACHE_TTL_DAYS)


def summary(book: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The metadata shown with a shelf entry."""
    if not book:
        return None
    return {
        "isbn": book.get("isbn") or book["_id"],
        "title": book.get("title") or "Unknown Title",
        "author": book.get("author") or "Unknown Author",
        "total_pages": book.get("total_pages") or 0,
        "cover_image_url": book.get("cover_image_url"),
        "categories": book.get("categories") or [],
        "published_year": published_year(book),
        "source": book.get("source"),
        **_medium(book),
    }


def search_result(book: Dict[str, Any]) -> Dict[str, Any]:
    result = {field: book.get(field) for field in FIELDS}
    result.update(
        isbn=book.get("isbn") or book["_id"],
        title=book.get("title") or "Unknown Title",
        author=book.get("author") or "Unknown Author",
        total_pages=book.get("total_pages") or 0,
        categories=book.get("categories") or [],
        is_webnovel=bool(book.get("is_webnovel")),
        published_year=published_year(book),
        **_medium(book),
    )
    return result


async def store(db, books: Sequence[Dict[str, Any]]) -> None:
    """Upsert parsed upstream books (keyed by ``isbn``) in one round trip."""
    now = datetime.utcnow()
    operations: List[UpdateOne] = []
    for book in books:
        document = {field: book[field] for field in FIELDS if book.get(field) is not None}
        document.update(last_api_update=now, ttl_days=settings.CACHE_TTL_DAYS)
        operations.append(UpdateOne({"_id": book["isbn"]}, {"$set": document}, upsert=True))
    if operations:
        await db.global_book_metadata.bulk_write(operations, ordered=False)
