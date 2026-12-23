from collections import Counter

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user_id
from app.core.metadata import summary
from app.db.mongodb import get_database
from app.schemas.book import DashboardResponse

router = APIRouter()


@router.get("", include_in_schema=False, response_model=DashboardResponse)
@router.get("/", response_model=DashboardResponse)
async def get_dashboard(user_id: str = Depends(get_current_user_id)):
    """The reader's shelf, most recently touched first, with counts."""
    db = get_database()
    rows = await db.user_books.find({"user_id": user_id}).sort("last_updated", -1).to_list(length=None)
    references = [row["book_ref_id"] for row in rows]
    found = await db.global_book_metadata.find({"_id": {"$in": references}}).to_list(length=None)
    metadata = {book["_id"]: book for book in found}

    books = [
        {**row, "id": str(row["_id"]), "book_metadata": summary(metadata[row["book_ref_id"]])}
        for row in rows
        if row["book_ref_id"] in metadata
    ]
    counts = Counter(book["status"] for book in books)
    return DashboardResponse(
        books=books,
        total_books=len(books),
        reading_count=counts["Reading"],
        completed_count=counts["Completed"],
    )
