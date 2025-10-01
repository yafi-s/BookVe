from fastapi import APIRouter, Depends, HTTPException
from typing import List, Dict
import logging

from app.db.mongodb import get_database
from app.api.deps import get_current_user_id

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/")
async def get_recommendations(
    user_id: str = Depends(get_current_user_id)
):
    """
    Get AI-powered book recommendations based on user's reading history.
    This is a placeholder endpoint for future LLM integration.
    """
    db = get_database()
    
    # Fetch user's books
    user_books_cursor = db.user_books.find({
        "user_id": user_id,
        "status": {"$in": ["Reading", "Completed"]}
    })
    user_books = await user_books_cursor.to_list(length=None)
    
    if not user_books:
        return {
            "message": "Start reading some books to get personalized recommendations!",
            "recommendations": []
        }
    
    # Gather user's reading preferences
    reading_data = {
        "completed_books": [],
        "reading_books": [],
        "favorite_authors": set(),
        "favorite_categories": set()
    }
    
    for book in user_books:
        book_metadata = await db.global_book_metadata.find_one({"_id": book["book_ref_id"]})
        
        if book_metadata:
            book_info = {
                "title": book_metadata["title"],
                "author": book_metadata["author"],
                "categories": book_metadata.get("categories", [])
            }
            
            if book["status"] == "Completed":
                reading_data["completed_books"].append(book_info)
            else:
                reading_data["reading_books"].append(book_info)
            
            reading_data["favorite_authors"].add(book_metadata["author"])
            reading_data["favorite_categories"].update(book_metadata.get("categories", []))
    
    # Convert sets to lists for JSON serialization
    reading_data["favorite_authors"] = list(reading_data["favorite_authors"])
    reading_data["favorite_categories"] = list(reading_data["favorite_categories"])
    
    # Placeholder response - will be replaced with actual LLM integration
    return {
        "user_preferences": reading_data,
        "recommendations": [
            {
                "title": "Placeholder Book 1",
                "author": "Placeholder Author",
                "reason": "Based on your interest in " + (reading_data["favorite_categories"][0] if reading_data["favorite_categories"] else "various genres"),
                "confidence": 0.85
            }
        ],
        "message": "LLM integration pending. This is a placeholder response."
    } 