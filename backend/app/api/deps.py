from typing import Optional
from fastapi import Header, HTTPException, status

async def get_current_user_id(
    x_session_id: Optional[str] = Header(None, alias="X-Session-ID")
) -> str:
    """
    Validate and return the user's session ID from the header.
    """
    if not x_session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session ID not provided"
        )
    return x_session_id 