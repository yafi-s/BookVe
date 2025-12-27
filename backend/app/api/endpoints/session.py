from fastapi import APIRouter, HTTPException
from datetime import datetime
import uuid
import logging

from app.schemas.user import SessionCreate, SessionResponse

router = APIRouter()
logger = logging.getLogger(__name__)

@router.post("/", response_model=SessionResponse)
async def create_session(session_data: SessionCreate = None):
    """
    Create a new unique session ID for a user.
    """
    try:
        # Generate unique session ID
        session_id = str(uuid.uuid4())
        
        logger.info(f"Created new session: {session_id}")
        
        return SessionResponse(
            session_id=session_id,
            created_at=datetime.utcnow().isoformat()
        )
    except Exception as e:
        logger.error(f"Error creating session: {e}")
        raise HTTPException(status_code=500, detail="Failed to create session") 