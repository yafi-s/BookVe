from fastapi import APIRouter, HTTPException, Depends, Query, Path
from typing import List, Optional
from datetime import datetime, timedelta
import logging
from bson import ObjectId
import asyncio
import random

from app.db.mongodb import get_database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user_id
from app.models.book import UserBook, GlobalBookMetadata, Note
from app.schemas.book import (
    BookAdd, BookUpdate, BookSearchResult, 
    UserBookResponse, NoteCreate, NoteResponse
)
from app.core.external_apis import GoogleBooksAPI, anilist_api, novgo_scraper
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/search/predictive", response_model=List[BookSearchResult])
async def predictive_search(
    q: str = Query(..., min_length=2, description="Search query"),
    limit: int = Query(8, description="Maximum results")
):
    """
    Fast predictive search using cached data and live AniList API.
    Perfect for dropdown suggestions.
    """
    if len(q) < 2:
        return []
    
    db = get_database()
    query = q.strip()
    results_map = {}
    
    # Search cached books first (up to the full limit)
    cached_results = await db.global_book_metadata.find(
        {
            "$or": [
                {"title": {"$regex": query, "$options": "i"}},
                {"author": {"$regex": query, "$options": "i"}}
            ]
        }
    ).limit(40).to_list(length=40)

    def upsert_candidate(candidate: dict) -> None:
        if not candidate:
            return
        isbn = candidate.get("isbn")
        if not isbn:
            return
        existing = results_map.get(isbn)
        if not existing:
            results_map[isbn] = candidate
            return
        candidate_score = (
            int(bool(candidate.get("cover_image_url")))
            + int(bool(candidate.get("description")))
            + int((candidate.get("total_pages") or 0) > 0)
        )
        existing_score = (
            int(bool(existing.get("cover_image_url")))
            + int(bool(existing.get("description")))
            + int((existing.get("total_pages") or 0) > 0)
        )
        if candidate_score > existing_score:
            results_map[isbn] = candidate

    for book in cached_results:
        book_dict = dict(book)
        book_dict["isbn"] = book_dict.pop("_id")
        book_dict.pop("last_api_update", None)
        book_dict.pop("ttl_days", None)
        book_dict["title"] = book_dict.get("title") or "Unknown Title"
        book_dict["author"] = book_dict.get("author") or "Unknown Author"
        book_dict["total_pages"] = book_dict.get("total_pages") or 0
        upsert_candidate(book_dict)

    async def fetch_google():
        try:
            return await GoogleBooksAPI.search_book(query, "all")
        except Exception as e:
            logger.warning(f"Google predictive search failed: {e}")
            return None

    async def fetch_anilist():
        try:
            return await anilist_api.search_light_novels(query, limit=limit)
        except Exception as e:
            logger.warning(f"AniList search failed in predictive search: {e}")
            return None

    google_results, anilist_results = await asyncio.gather(
        fetch_google(),
        fetch_anilist()
    )

    cache_tasks = []

    if google_results and "items" in google_results:
        for item in google_results["items"][:limit * 2]:
            parsed = GoogleBooksAPI.parse_book_data(item)
            if not parsed:
                volume = item.get("volumeInfo", {})
                volume_id = item.get("id")
                title = volume.get("title")
                if not volume_id or not title:
                    continue
                parsed = {
                    "isbn": f"google_{volume_id}",
                    "title": title,
                    "author": ", ".join(volume.get("authors", ["Unknown Author"])),
                    "total_pages": volume.get("pageCount", 0),
                    "cover_image_url": GoogleBooksAPI._select_cover_url(volume.get("imageLinks")),
                    "description": volume.get("description"),
                    "published_date": volume.get("publishedDate"),
                    "publisher": volume.get("publisher"),
                    "categories": volume.get("categories", [])
                }
            parsed["source"] = "google"
            parsed["title"] = parsed.get("title") or "Unknown Title"
            parsed["author"] = parsed.get("author") or "Unknown Author"
            parsed["total_pages"] = parsed.get("total_pages") or 0
            upsert_candidate(parsed)
            if len(cache_tasks) < limit:
                cache_tasks.append(cache_book_metadata(db, parsed))

    if anilist_results:
        for novel in anilist_results[:limit * 2]:
            parsed = anilist_api.parse_novel_data(novel)
            if not parsed:
                continue
            parsed["title"] = parsed.get("title") or "Unknown Title"
            parsed["author"] = parsed.get("author") or "Unknown Author"
            parsed["total_pages"] = parsed.get("total_pages") or 0
            upsert_candidate(parsed)
            if parsed.get("total_pages", 0) > 0 and len(cache_tasks) < limit * 2:
                cache_tasks.append(cache_book_metadata(db, parsed))

    if cache_tasks:
        await asyncio.gather(*cache_tasks, return_exceptions=True)

    query_lower = query.lower()

    def score(candidate: dict) -> float:
        title = (candidate.get("title") or "").lower()
        author = (candidate.get("author") or "").lower()
        score_value = 0.0
        if title == query_lower:
            score_value += 6.0
        if title.startswith(query_lower):
            score_value += 4.0
        if query_lower in title:
            score_value += 2.0
        if author.startswith(query_lower):
            score_value += 1.5
        if query_lower in author:
            score_value += 1.0
        if candidate.get("cover_image_url"):
            score_value += 0.2
        if candidate.get("source") == "google":
            score_value += 0.1
        return score_value

    ranked = sorted(results_map.values(), key=score, reverse=True)
    results = [BookSearchResult(**item) for item in ranked[:limit]]
    return results

@router.get("/search", response_model=List[BookSearchResult])
async def search_books(
    q: str = Query(..., description="Search query"),
    search_type: str = Query("all", description="Search type: all, isbn, title, author"),
    include_webnovels: bool = Query(True, description="Include webnovels in search"),
    source: str = Query("all", description="Source: all, google, anilist, webnovel, novgo")
):
    """
    Search for books using multiple APIs with intelligent caching.
    """
    results = []
    db = get_database()
    
    # First, search cached data
    if source in ["all", "cache", "novgo"]:
        now = datetime.utcnow()
        cached_results = []
        all_cached = await db.global_book_metadata.find(
            {
                "$or": [
                    {"title": {"$regex": q, "$options": "i"}},
                    {"author": {"$regex": q, "$options": "i"}}
                ]
            }
        ).to_list(length=1000)
        for book in all_cached:
            ttl_days = book.get("ttl_days", settings.CACHE_TTL_DAYS)
            cache_age = now - book.get("last_api_update", datetime.min)
            if cache_age < timedelta(days=ttl_days):
                cached_results.append(book)
        # Return all fresh cached entries
        for book in cached_results:
            book_dict = dict(book)
            book_dict["isbn"] = book_dict.pop("_id")
            book_dict.pop("last_api_update", None)
            book_dict.pop("ttl_days", None)
            results.append(BookSearchResult(**book_dict))
    
    # Search Google Books
    if source in ["all", "google"] and search_type != "webnovel":
        google_results = await GoogleBooksAPI.search_book(q, search_type)
        if google_results and "items" in google_results:
            for item in google_results["items"][:10]:
                parsed = GoogleBooksAPI.parse_book_data(item)
                if parsed and not any(r.isbn == parsed["isbn"] for r in results):
                    parsed["source"] = "google"
                    results.append(BookSearchResult(**parsed))
    
    # Search AniList for light novels
    if source in ["all", "anilist"] and include_webnovels:
        anilist_results = await anilist_api.search_light_novels(q, limit=20)
        if anilist_results:
            for novel in anilist_results:
                parsed = anilist_api.parse_novel_data(novel)
                if parsed and not any(r.isbn == parsed["isbn"] for r in results):
                    # Filter out books with 0 pages
                    if parsed.get("total_pages", 0) > 0:
                        results.append(BookSearchResult(**parsed))
                        await cache_book_metadata(db, parsed)
    
    # Filter out books with 0 pages from final results (strictly > 0)
    filtered_results = [r for r in results if r.total_pages > 0]
    return filtered_results

async def cache_book_metadata(db, book_data: dict, ttl_days_override: Optional[int] = None):
    """Helper function to cache book metadata with appropriate TTL."""
    book_data_copy = book_data.copy()
    book_data_copy["_id"] = book_data_copy.pop("isbn")
    book_data_copy["last_api_update"] = datetime.utcnow()
    if ttl_days_override is not None:
        book_data_copy["ttl_days"] = ttl_days_override
    elif book_data_copy.get("source") == "novgo_scrape":
        book_data_copy["ttl_days"] = 30
    else:
        book_data_copy["ttl_days"] = settings.CACHE_TTL_DAYS
    await db.global_book_metadata.update_one(
        {"_id": book_data_copy["_id"]},
        {"$set": book_data_copy},
        upsert=True
    )

@router.post("/", response_model=UserBookResponse)
async def add_book(
    book_data: BookAdd,
    user_id: str = Depends(get_current_user_id)
):
    """
    Add a book to user's library with intelligent caching.
    """
    db = get_database()
    
    # Check if user already has this book
    existing = await db.user_books.find_one({
        "user_id": user_id,
        "book_ref_id": book_data.isbn
    })
    
    if existing:
        raise HTTPException(status_code=400, detail="Book already in your library")
    
    # Check cache first
    cached_book = await db.global_book_metadata.find_one({"_id": book_data.isbn})
    
    # Determine if cache is fresh (within TTL)
    cache_is_fresh = False
    if cached_book:
        cache_age = datetime.utcnow() - cached_book.get("last_api_update", datetime.min)
        ttl_days = cached_book.get("ttl_days", settings.CACHE_TTL_DAYS)
        cache_is_fresh = cache_age < timedelta(days=ttl_days)
    
    book_metadata = None
    
    if not cached_book or not cache_is_fresh:
        # Fetch from appropriate API
        if book_data.isbn.startswith("anilist_"):
            # Extract AniList ID
            anilist_id = int(book_data.isbn.replace("anilist_", ""))
            # Search for the book by title to get fresh data
            anilist_results = await anilist_api.search_light_novels(book_data.title, limit=1)
            if anilist_results:
                book_metadata = anilist_api.parse_novel_data(anilist_results[0])
        else:
            # Search Google Books by ISBN
            google_result = await GoogleBooksAPI.search_book(book_data.isbn, "isbn")
            
            if google_result and "items" in google_result and len(google_result["items"]) > 0:
                book_metadata = GoogleBooksAPI.parse_book_data(google_result["items"][0])
        
        if not book_metadata:
            # If API fails, try to use provided data
            if not all([book_data.title, book_data.author]):
                raise HTTPException(status_code=404, detail="Book not found and insufficient data provided")
            
            book_metadata = {
                "isbn": book_data.isbn,
                "title": book_data.title,
                "author": book_data.author,
                "total_pages": 0,
                "cover_image_url": None,
                "source": "manual"
            }
        
        # Update cache
        await cache_book_metadata(db, book_metadata)
    else:
        book_metadata = cached_book
    
    # Determine reference id consistently (cached uses _id, fresh path used isbn)
    book_ref_id = book_metadata.get("_id") or book_metadata.get("isbn")
    if not book_ref_id:
        logger.error("Book metadata missing identifier: %s", book_metadata)
        raise HTTPException(status_code=500, detail="Book metadata missing identifier")

    # Create user book entry
    user_book = UserBook(
        user_id=user_id,
        book_ref_id=book_ref_id,
        is_webnovel=book_metadata.get("is_webnovel", False)
    )
    
    try:
        result = await db.user_books.insert_one(user_book.dict(by_alias=True))
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="Book already in your library")
    except Exception as e:
        logger.error(f"Failed to add book: {e}")
        raise HTTPException(status_code=500, detail="Failed to add book")
    
    # Prepare response
    response_book = user_book.dict()
    response_book["id"] = str(result.inserted_id)
    response_book["book_metadata"] = {
        "isbn": book_ref_id,
        "title": book_metadata.get("title"),
        "author": book_metadata.get("author"),
        "total_pages": book_metadata.get("total_pages", 0),
        "cover_image_url": book_metadata.get("cover_image_url")
    }
    
    return UserBookResponse(**response_book)

@router.put("/{book_id}", response_model=UserBookResponse)
async def update_book_progress(
    book_id: str,
    update_data: BookUpdate,
    user_id: str = Depends(get_current_user_id)
):
    """
    Update reading progress for a book.
    """
    db = get_database()
    try:
        book_object_id = ObjectId(book_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    user_book = await db.user_books.find_one({
        "_id": book_object_id,
        "user_id": user_id
    })
    if not user_book:
        raise HTTPException(status_code=404, detail="Book not found")
    update_dict = update_data.dict(exclude_unset=True)
    update_dict["last_updated"] = datetime.utcnow()
    if "pages_read" in update_dict:
        book_metadata = await db.global_book_metadata.find_one({"_id": user_book["book_ref_id"]})
        if book_metadata and book_metadata["total_pages"] > 0:
            progress_percent = (update_dict["pages_read"] / book_metadata["total_pages"]) * 100
            if progress_percent == 0:
                update_dict["status"] = "To Read"
            elif progress_percent >= 100:
                update_dict["status"] = "Completed"
                update_dict["pages_read"] = book_metadata["total_pages"]
            else:
                update_dict["status"] = "Reading"
    await db.user_books.update_one(
        {"_id": book_object_id},
        {"$set": update_dict}
    )
    updated_book = await db.user_books.find_one({"_id": book_object_id})
    book_metadata = await db.global_book_metadata.find_one({"_id": updated_book["book_ref_id"]})
    response_book = dict(updated_book)
    response_book["id"] = str(response_book.pop("_id"))
    response_book["book_metadata"] = {
        "isbn": book_metadata["_id"],
        "title": book_metadata["title"],
        "author": book_metadata["author"],
        "total_pages": book_metadata["total_pages"],
        "cover_image_url": book_metadata.get("cover_image_url")
    }
    return UserBookResponse(**response_book)

@router.delete("/{book_id}")
async def delete_book(
    book_id: str,
    user_id: str = Depends(get_current_user_id)
):
    """
    Remove a book from user's library.
    """
    db = get_database()
    try:
        book_object_id = ObjectId(book_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    result = await db.user_books.delete_one({
        "_id": book_object_id,
        "user_id": user_id
    })
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Book not found")
    return {"message": "Book removed successfully"}

@router.post("/{book_id}/notes", response_model=NoteResponse)
async def add_note(
    book_id: str,
    note_data: NoteCreate,
    user_id: str = Depends(get_current_user_id)
):
    """
    Add a note to a book.
    """
    db = get_database()
    try:
        book_object_id = ObjectId(book_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    user_book = await db.user_books.find_one({
        "_id": book_object_id,
        "user_id": user_id
    })
    if not user_book:
        raise HTTPException(status_code=404, detail="Book not found")
    note = Note(text=note_data.text)
    await db.user_books.update_one(
        {"_id": book_object_id},
        {
            "$push": {"notes": note.dict()},
            "$set": {"last_updated": datetime.utcnow()}
        }
    )
    return NoteResponse(**note.dict())

@router.get("/{book_id}/notes", response_model=List[NoteResponse])
async def get_notes(
    book_id: str,
    user_id: str = Depends(get_current_user_id)
):
    """
    Get all notes for a book.
    """
    db = get_database()
    try:
        book_object_id = ObjectId(book_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    user_book = await db.user_books.find_one({
        "_id": book_object_id,
        "user_id": user_id
    })
    if not user_book:
        raise HTTPException(status_code=404, detail="Book not found")
    return [NoteResponse(**note) for note in user_book.get("notes", [])] 

@router.delete("/{book_id}/notes/{note_id}", response_model=dict)
async def delete_note(
    book_id: str,
    note_id: str = Path(..., description="The note's unique ID"),
    user_id: str = Depends(get_current_user_id)
):
    """
    Delete a note from a book.
    """
    db = get_database()
    try:
        book_object_id = ObjectId(book_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid book ID format")
    result = await db.user_books.update_one(
        {"_id": book_object_id, "user_id": user_id},
        {"$pull": {"notes": {"note_id": note_id}}, "$set": {"last_updated": datetime.utcnow()}}
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Note not found or already deleted")
    return {"message": "Note deleted"} 

@router.post("/admin/scrape-novgo", include_in_schema=False)
async def batch_scrape_novgo(
    pages: int = Query(5, description="Number of pages to scrape"),
    api_key: str = Query(..., description="Admin API key"),
    ttl_days: Optional[int] = Query(None, description="Override cache TTL days for scraped novels")
):
    if api_key != settings.ADMIN_API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API key")
    db = get_database()
    total_scraped = 0
    for page in range(1, pages + 1):
        logger.info(f"Scraping Novgo page {page}/{pages}")
        novels = await novgo_scraper.scrape_popular_novels(page, limit=20)
        if novels:
            for novel in novels:
                await cache_book_metadata(db, novel, ttl_days_override=ttl_days)
                total_scraped += 1
        await asyncio.sleep(random.uniform(2, 4))
    return {"message": f"Successfully scraped {total_scraped} novels from {pages} pages"} 
