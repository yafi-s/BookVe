from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field
from bson import ObjectId

class PyObjectId(ObjectId):
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid objectid")
        return ObjectId(v)

    @classmethod
    def _get_pydantic_json_schema__(cls, schema):
        return {"type": "string"}

class Note(BaseModel):
    note_id: str = Field(default_factory=lambda: str(ObjectId()))
    text: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class UserBook(BaseModel):
    id: Optional[PyObjectId] = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    book_ref_id: str  # ISBN or webnovel ID reference
    pages_read: int = 0
    status: str = "To Read"  # "To Read", "Reading", "Completed"
    notes: List[Note] = []
    added_at: datetime = Field(default_factory=datetime.utcnow)
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    is_webnovel: bool = False  # Flag to identify webnovels

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

class GlobalBookMetadata(BaseModel):
    isbn: str = Field(..., alias="_id")  # ISBN or unique ID
    title: str
    author: str
    total_pages: int
    cover_image_url: Optional[str] = None
    description: Optional[str] = None
    published_date: Optional[str] = None
    publisher: Optional[str] = None
    categories: List[str] = []
    last_api_update: datetime = Field(default_factory=datetime.utcnow)
    is_webnovel: bool = False
    rating: Optional[str] = None  # For webnovels
    status: Optional[str] = None  # For webnovels (OnGoing, Completed, etc.)
    source: Optional[str] = None  # Add this field
    ttl_days: Optional[int] = None  # Add this field for custom TTL

    class Config:
        populate_by_name = True 