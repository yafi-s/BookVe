from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field

class BookBase(BaseModel):
    isbn: str
    title: str
    author: str
    total_pages: int
    cover_image_url: Optional[str] = None

class BookAdd(BaseModel):
    isbn: Optional[str] = None
    title: Optional[str] = None
    author: Optional[str] = None

class BookUpdate(BaseModel):
    pages_read: Optional[int] = None
    status: Optional[str] = None

class NoteCreate(BaseModel):
    text: str

class NoteResponse(BaseModel):
    note_id: str
    text: str
    created_at: datetime

class UserBookResponse(BaseModel):
    id: str
    user_id: str
    book_ref_id: str
    pages_read: int
    status: str
    notes: List[NoteResponse]
    added_at: datetime
    last_updated: datetime
    book_metadata: Optional[BookBase] = None

class BookSearchResult(BaseModel):
    isbn: str
    title: str
    author: str
    total_pages: int
    cover_image_url: Optional[str] = None
    description: Optional[str] = None
    source: Optional[str] = "google"  # "google", "anilist", "webnovel"
    is_webnovel: Optional[bool] = False
    rating: Optional[str] = None
    published_date: Optional[str] = None
    publisher: Optional[str] = None
    categories: Optional[List[str]] = None

class DashboardResponse(BaseModel):
    books: List[UserBookResponse]
    total_books: int
    reading_count: int
    completed_count: int 