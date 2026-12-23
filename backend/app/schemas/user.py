from typing import Optional

from pydantic import BaseModel


class SessionCreate(BaseModel):
    user_agent: Optional[str] = None

class SessionResponse(BaseModel):
    session_id: str
    created_at: str 