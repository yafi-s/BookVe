import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter

from app.schemas.user import SessionCreate, SessionResponse

router = APIRouter()


@router.post("", include_in_schema=False, response_model=SessionResponse)
@router.post("/", response_model=SessionResponse)
async def create_session(session_data: Optional[SessionCreate] = None):
    """Issue a session ID. It is the reader's only credential, so it is never logged."""
    return SessionResponse(session_id=str(uuid.uuid4()), created_at=datetime.utcnow().isoformat())
