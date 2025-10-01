from fastapi import APIRouter, Depends
from typing import List
import logging

from app.db.mongodb import get_database
from app.api.deps import get_current_user_id
from app.schemas.book import DashboardResponse, UserBookResponse

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/", response_model=DashboardResponse)
async def get_dashboard(
    user_id: str = Depends(get_current_user_id)
):
    """
    Get user's dashboard with all books and statistics.
    """
    db = get_database()
    
    # Fetch all user's books
    user_books_cursor = db.user_books.find({"user_id": user_id})
    user_books = await user_books_cursor.to_list(length=None)
    
    # Fetch metadata for all books
    books_with_metadata = []
    reading_count = 0
    completed_count = 0
    
    for book in user_books:
        # Get book metadata
        book_metadata = await db.global_book_metadata.find_one({"_id": book["book_ref_id"]})
        
        if book_metadata:
            # Prepare response
            response_book = dict(book)
            response_book["id"] = str(response_book.pop("_id"))
            response_book["book_metadata"] = {
                "isbn": book_metadata["_id"],
                "title": book_metadata["title"],
                "author": book_metadata["author"],
                "total_pages": book_metadata["total_pages"],
                "cover_image_url": book_metadata.get("cover_image_url")
            }
            
            books_with_metadata.append(UserBookResponse(**response_book))
            
            # Count statistics
            if book["status"] == "Reading":
                reading_count += 1
            elif book["status"] == "Completed":
                completed_count += 1
    
    # Sort books by last_updated (most recent first)
    books_with_metadata.sort(key=lambda x: x.last_updated, reverse=True)
    
    return DashboardResponse(
        books=books_with_metadata,
        total_books=len(books_with_metadata),
        reading_count=reading_count,
        completed_count=completed_count
    ) 