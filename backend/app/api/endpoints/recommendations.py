from fastapi import APIRouter, Depends, HTTPException
import logging

from app.db.mongodb import get_database
from app.api.deps import get_current_user_id
from app.core.llm_service import LLMService

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/")
async def get_recommendations(
    user_id: str = Depends(get_current_user_id)
):
    """
    Get book recommendations based on user's reading history.
    Returns only book cards (no LLM text).
    """
    db = get_database()
    service = LLMService()

    try:
        recommendations = await service.get_recommendations(db, user_id)
    except Exception as exc:
        logger.error("Failed to build recommendations: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to build recommendations")

    return {
        "recommendations": recommendations
    }
