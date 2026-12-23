from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints
from typing_extensions import Annotated

Status = Literal["To Read", "Reading", "Completed"]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class BookBase(BaseModel):
    isbn: str
    title: str
    author: str
    total_pages: int
    cover_image_url: Optional[str] = None
    categories: List[str] = []
    published_year: Optional[int] = None
    source: Optional[str] = None
    kind: str = "book"  # or manga, manhwa, manhua, light novel
    chapters: Optional[int] = None
    volumes: Optional[int] = None


class BookAdd(BaseModel):
    isbn: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]] = None
    title: Optional[ShortText] = None
    author: Optional[ShortText] = None


class BookUpdate(BaseModel):
    pages_read: Optional[int] = Field(None, ge=0, le=1_000_000)
    status: Optional[Status] = None


class NoteCreate(BaseModel):
    text: NoteText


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


class BookSearchResult(BookBase):
    description: Optional[str] = None
    source: Optional[str] = "google"
    is_webnovel: Optional[bool] = False
    rating: Optional[str] = None
    published_date: Optional[str] = None
    publisher: Optional[str] = None


class DashboardResponse(BaseModel):
    books: List[UserBookResponse]
    total_books: int
    reading_count: int
    completed_count: int


class ShelfReference(BaseModel):
    book_id: str
    title: Optional[str] = None


class Recommendation(BaseModel):
    id: str
    title: str
    author: str
    total_pages: int
    published_year: Optional[int] = None
    categories: List[str]
    cover_image_url: Optional[str] = None
    description: Optional[str] = None
    kind: str = "book"
    chapters: Optional[int] = None
    volumes: Optional[int] = None
    why: str
    because_of: List[ShelfReference]
    shared_themes: List[str]


class RecommendationsResponse(BaseModel):
    engine: Literal["learned", "local", "lexical", "llm"]
    recommendations: List[Recommendation]
