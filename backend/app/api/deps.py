import uuid
from typing import Optional

from fastapi import Header, HTTPException, status


async def get_current_user_id(x_session_id: Optional[str] = Header(None, alias="X-Session-ID")) -> str:
    """The session ID is the only credential, so accept nothing weaker than the UUID4s we issue."""
    if not x_session_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ID not provided")
    try:
        parsed = uuid.UUID(x_session_id)
    except ValueError:
        parsed = None
    if parsed is None or parsed.version != 4:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ID is not valid; create one with POST /session")
    return str(parsed)
