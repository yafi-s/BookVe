"""Background lookups that make the *next* request better. Nothing here delays a response.

Each query is answered at most once a week per deployment, recorded in ``enrichment_log`` (a
TTL index expires the entries). One that failed may be tried again after an hour.
"""
from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List

from pymongo.errors import DuplicateKeyError

from app.config import settings
from app.core import metadata
from app.core.external_apis import GoogleBooksAPI, anilist_api
from app.db.mongodb import ENRICHMENT_TTL
from app.recommender.learned.engine import engine
from app.recommender.ranking import STATUS_WEIGHT
from app.recommender.text import work_key

logger = logging.getLogger(__name__)


async def _first_time(db, key: str) -> bool:
    try:
        await db.enrichment_log.insert_one({"_id": key, "at": datetime.utcnow()})
        return True
    except DuplicateKeyError:
        return False


async def _retry_soon(db, key: str) -> None:
    due = datetime.utcnow() - ENRICHMENT_TTL + timedelta(hours=1)
    await db.enrichment_log.update_one({"_id": key}, {"$set": {"at": due}})


async def _google(db, key: str, query: str, kind: str) -> List[Dict[str, Any]]:
    if not await _first_time(db, key):
        return []
    found = await GoogleBooksAPI.search_book(query, kind)
    if found is None:
        await _retry_soon(db, key)
        return []
    return [book for item in found.get("items", []) if (book := GoogleBooksAPI.parse_book_data(item))]


async def _anilist(db, query: str) -> List[Dict[str, Any]]:
    key = f"anilist:{query.lower()}"
    if not await _first_time(db, key):
        return []
    found = await anilist_api.search_light_novels(query, limit=10)
    if found is None:
        await _retry_soon(db, key)
        return []
    return [book for item in found if (book := anilist_api.parse_novel_data(item))]


async def enrich(db, shelf: List[Dict[str, Any]], shown: List[Dict[str, Any]]) -> None:
    if not settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT or not shelf:
        return
    try:
        await asyncio.gather(_more_like(db, shelf), *(_find_cover(db, item) for item in shown))
    except Exception as exc:
        logger.warning("Enrichment failed: %s", type(exc).__name__)


async def _more_like(db, shelf: List[Dict[str, Any]]) -> None:
    authors: Counter = Counter()
    genres: Counter = Counter()
    for book in shelf:
        weight = STATUS_WEIGHT.get(book.get("status", ""), 0.5)
        if book.get("author") and book["author"] != "Unknown Author":
            authors[book["author"]] += weight
        genres.update({genre: weight for genre in book.get("categories") or []})

    tasks = [_google(db, f"google:author:{name.lower()}", name, "author") for name, _ in authors.most_common(2)]
    tasks += [_google(db, f"google:subject:{name.lower()}", name, "subject") for name, _ in genres.most_common(2)]
    if any(book.get("is_webnovel") for book in shelf):
        tasks += [_anilist(db, name) for name, _ in genres.most_common(2)]
    batches = await asyncio.gather(*tasks)
    # Without a description or page count a book can neither be ranked nor tracked properly.
    useful = {b["isbn"]: b for batch in batches for b in batch if b.get("description") and b.get("total_pages")}
    await metadata.store(db, list(useful.values()))


async def _find_cover(db, item: Dict[str, Any]) -> None:
    if item.get("cover_image_url"):
        return
    wanted, series = work_key(item), engine.place({"_id": item["id"]})
    volume = " Vol. 1" if series and series.is_series else ""
    for book in await _google(db, f"cover:{item['id']}", f"{item['title']}{volume} {item['author']}", "all"):
        # Only the same work, or a volume of the same series: a wrong cover is worse than none.
        same = work_key(book) == wanted or (volume and engine.place(book) == series)
        if book.get("cover_image_url") and same:
            await db.global_book_metadata.update_one(
                {"_id": item["id"]}, {"$set": {"cover_image_url": book["cover_image_url"]}}
            )
            return
