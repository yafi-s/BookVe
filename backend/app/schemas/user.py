from pydantic import BaseModel
from typing import Optional

class SessionCreate(BaseModel):
    user_agent: Optional[str] = None

class SessionResponse(BaseModel):
    session_id: str
    created_at: str 