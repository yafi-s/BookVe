import asyncio
import hashlib
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.api.deps import get_current_user_id
from app.core.external_apis import GoogleBooksAPI, anilist_api
from app.core.metadata import is_fresh, search_result, store, summary
from app.db.mongodb import get_database
from app.recommender.text import work_key
from app.schemas.book import (
    BookAdd,
    BookSearchResult,
    BookUpdate,
    NoteCreate,
    NoteResponse,
    UserBookResponse,
)

router = APIRouter()

MAX_NOTES = 500
OURS = ("seed", "library")  # shipped with the app


def book_object_id(book_id: str) -> ObjectId:
    if not ObjectId.is_valid(book_id):
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    return ObjectId(book_id)


# --- search -------------------------------------------------------------------


async def _cached(db, query: str, limit: int) -> List[Dict[str, Any]]:
    # The query is text, not a pattern. Books one reader typed in by hand stay out of everyone's search.
    pattern = {"$regex": re.escape(query), "$options": "i"}
    return await db.global_book_metadata.find(
        {"$or": [{"title": pattern}, {"author": pattern}, {"aliases": pattern}], "source": {"$ne": "manual"}}
    ).limit(limit).to_list(length=limit)


async def _google(query: str, kind: str) -> List[Dict[str, Any]]:
    found = await GoogleBooksAPI.search_book(query, kind)
    return [book for item in (found or {}).get("items", []) if (book := GoogleBooksAPI.parse_book_data(item))]


async def _anilist(query: str, limit: int) -> List[Dict[str, Any]]:
    found = await anilist_api.search_light_novels(query, limit=limit)
    return [book for item in found or [] if (book := anilist_api.parse_novel_data(item))]


async def _nothing() -> List[Dict[str, Any]]:
    return []


def _merge(cached: List[Dict[str, Any]], live: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cached first, live results fill in; a starter-catalogue entry yields to a live edition with a cover."""
    covered = {work_key(book) for book in live if book.get("cover_image_url")}
    results = {
        book["_id"]: search_result(book)
        for book in cached
        if not (book.get("source") in OURS and not book.get("cover_image_url") and work_key(book) in covered)
    }
    for book in live:
        results.setdefault(book["isbn"], search_result({**book, "_id": book["isbn"]}))
    return list(results.values())


@router.get("/search/predictive", response_model=List[BookSearchResult])
async def predictive_search(
    q: str = Query(..., min_length=2, max_length=200, description="Search query"),
    limit: int = Query(8, ge=1, le=20, description="Maximum results"),
):
    """Ranked suggestions for a search box."""
    db = get_database()
    query = q.strip()
    cached, google, anilist = await asyncio.gather(
        _cached(db, query, 40), _google(query, "all"), _anilist(query, limit)
    )
    await store(db, [*google, *(book for book in anilist if book.get("total_pages"))])
    needle = query.lower()

    def score(book: Dict[str, Any]) -> float:
        title, author = book["title"].lower(), book["author"].lower()
        return (
            6.0 * (title == needle)
            + 4.0 * title.startswith(needle)
            + 2.0 * (needle in title)
            + 1.5 * author.startswith(needle)
            + 1.0 * (needle in author)
            + 0.2 * bool(book["cover_image_url"])
            + 0.1 * (book["source"] == "google")
        )

    return sorted(_merge(cached, [*google, *anilist]), key=score, reverse=True)[:limit]


@router.get("/search", response_model=List[BookSearchResult])
async def search_books(
    q: str = Query(..., min_length=1, max_length=200, description="Search query"),
    search_type: str = Query("all", description="Search type: all, isbn, title, author"),
    include_webnovels: bool = Query(True, description="Include webnovels in search"),
    source: str = Query("all", description="Source: all, cache, google, anilist"),
):
    """Search the local catalogue, Google Books and AniList together."""
    db = get_database()
    cached, google, anilist = await asyncio.gather(
        _cached(db, q.strip(), 60) if source in ("all", "cache") else _nothing(),
        _google(q, search_type) if source in ("all", "google") else _nothing(),
        _anilist(q, 20) if source in ("all", "anilist") and include_webnovels else _nothing(),
    )
    live = [book for book in [*google, *anilist] if book.get("total_pages")]
    await store(db, live)
    cached = [
        book
        for book in cached
        if is_fresh(book)
        and (book.get("total_pages") or book.get("source") in OURS)
        and (include_webnovels or not book.get("is_webnovel"))
    ]
    return _merge(cached, live)


# --- shelf --------------------------------------------------------------------


async def _fetch(book_id: str, title: Optional[str]) -> Optional[Dict[str, Any]]:
    """Look one book up at its source. Returns it only if it really is the book asked for."""
    if book_id.startswith("anilist_"):
        found = await _anilist(title, 10) if title else []
        return next((book for book in found if book["isbn"] == book_id), None)
    if book_id.startswith("google_"):
        volume = await GoogleBooksAPI.get_volume(book_id.removeprefix("google_"))
        book = GoogleBooksAPI.parse_book_data(volume) if volume else None
        return {**book, "isbn": book_id} if book else None
    found = await GoogleBooksAPI.search_book(book_id, "isbn")
    for item in (found or {}).get("items", []):
        identifiers = {i.get("identifier") for i in item.get("volumeInfo", {}).get("industryIdentifiers", [])}
        if book_id in identifiers and (book := GoogleBooksAPI.parse_book_data(item)):
            return {**book, "isbn": book_id}
    return None


async def _add_manual(db, user_id: str, book: BookAdd) -> Dict[str, Any]:
    """Store a hand-typed book under an id private to this session.

    Filing it under the given ISBN would let one session rename that book for everyone.
    """
    seed = f"{user_id}|{book.isbn}" if book.isbn else str(uuid.uuid4())
    document = {
        "_id": f"manual_{hashlib.sha256(seed.encode()).hexdigest()[:24]}",
        "isbn": book.isbn,
        "title": book.title,
        "author": book.author,
        "total_pages": 0,
        "cover_image_url": None,
        "source": "manual",
        "last_api_update": datetime.utcnow(),
    }
    await db.global_book_metadata.update_one({"_id": document["_id"]}, {"$setOnInsert": document}, upsert=True)
    return document


@router.post("", include_in_schema=False, response_model=UserBookResponse)
@router.post("/", response_model=UserBookResponse)
async def add_book(book_data: BookAdd, user_id: str = Depends(get_current_user_id)):
    """Add a book to the reader's shelf. 409 if it is already there."""
    db = get_database()
    book = None
    if book_data.isbn:
        book = await db.global_book_metadata.find_one({"_id": book_data.isbn, "source": {"$ne": "manual"}})
        if not book or not is_fresh(book):
            fetched = await _fetch(book_data.isbn, book_data.title or (book or {}).get("title"))
            if fetched:
                await store(db, [fetched])
                book = await db.global_book_metadata.find_one({"_id": book_data.isbn})
            # Otherwise keep a stale copy if there is one: old metadata beats none.
    if not book:
        if not (book_data.title and book_data.author):
            raise HTTPException(status_code=404, detail="Book not found; give a title and author to add it by hand")
        book = await _add_manual(db, user_id, book_data)

    now = datetime.utcnow()
    entry = {
        "user_id": user_id,
        "book_ref_id": book["_id"],
        "pages_read": 0,
        "status": "To Read",
        "notes": [],
        "added_at": now,
        "last_updated": now,
        "is_webnovel": bool(book.get("is_webnovel")),
    }
    try:
        result = await db.user_books.insert_one(entry)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Book already in your library") from None
    return {**entry, "id": str(result.inserted_id), "book_metadata": summary(book)}


@router.put("/{book_id}", response_model=UserBookResponse)
async def update_book_progress(
    book_id: str, update_data: BookUpdate, user_id: str = Depends(get_current_user_id)
):
    """Update pages read and status. When the length is known, pages decide the status."""
    db = get_database()
    mine = {"_id": book_object_id(book_id), "user_id": user_id}
    entry = await db.user_books.find_one(mine)
    if not entry:
        raise HTTPException(status_code=404, detail="Book not found")
    book = await db.global_book_metadata.find_one({"_id": entry["book_ref_id"]})

    changes = update_data.model_dump(exclude_none=True)
    total = (book or {}).get("total_pages") or 0
    if "pages_read" in changes and total:
        pages = changes["pages_read"] = min(changes["pages_read"], total)
        changes["status"] = "Completed" if pages == total else "Reading" if pages else "To Read"
    changes["last_updated"] = datetime.utcnow()
    updated = await db.user_books.find_one_and_update(
        mine, {"$set": changes}, return_document=ReturnDocument.AFTER
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Book not found")
    return {**updated, "id": str(updated["_id"]), "book_metadata": summary(book)}


@router.delete("/{book_id}")
async def delete_book(book_id: str, user_id: str = Depends(get_current_user_id)):
    """Remove a book, with its notes, from the reader's shelf."""
    result = await get_database().user_books.delete_one({"_id": book_object_id(book_id), "user_id": user_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Book not found")
    return {"message": "Book removed successfully"}


# --- notes --------------------------------------------------------------------


@router.post("/{book_id}/notes", response_model=NoteResponse)
async def add_note(book_id: str, note_data: NoteCreate, user_id: str = Depends(get_current_user_id)):
    db = get_database()
    mine = {"_id": book_object_id(book_id), "user_id": user_id}
    note = {"note_id": str(ObjectId()), "text": note_data.text, "created_at": datetime.utcnow()}
    result = await db.user_books.update_one(
        {**mine, f"notes.{MAX_NOTES - 1}": {"$exists": False}},
        {"$push": {"notes": note}, "$set": {"last_updated": note["created_at"]}},
    )
    if result.matched_count == 0:
        if await db.user_books.find_one(mine, {"_id": 1}):
            raise HTTPException(status_code=409, detail=f"A book can hold at most {MAX_NOTES} notes")
        raise HTTPException(status_code=404, detail="Book not found")
    return note


@router.get("/{book_id}/notes", response_model=List[NoteResponse])
async def get_notes(book_id: str, user_id: str = Depends(get_current_user_id)):
    entry = await get_database().user_books.find_one(
        {"_id": book_object_id(book_id), "user_id": user_id}, {"notes": 1}
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Book not found")
    return entry.get("notes", [])


@router.delete("/{book_id}/notes/{note_id}", response_model=dict)
async def delete_note(book_id: str, note_id: str, user_id: str = Depends(get_current_user_id)):
    # Matching on the note itself is what makes a missing note a 404.
    result = await get_database().user_books.update_one(
        {"_id": book_object_id(book_id), "user_id": user_id, "notes.note_id": note_id},
        {"$pull": {"notes": {"note_id": note_id}}, "$set": {"last_updated": datetime.utcnow()}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Note not found or already deleted")
    return {"message": "Note deleted"}
