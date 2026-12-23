from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.api.deps import get_current_user_id
from app.core.enrichment import enrich
from app.db.mongodb import get_database
from app.recommender.service import Kind, recommend
from app.schemas.book import RecommendationsResponse

router = APIRouter()


@router.get("", include_in_schema=False, response_model=RecommendationsResponse)
@router.get("/", response_model=RecommendationsResponse)
async def get_recommendations(
    background: BackgroundTasks,
    limit: int = Query(6, ge=1, le=12),
    kind: Kind = Query("all", description="all follows the shelf; books or comics asks for one of them"),
    user_id: str = Depends(get_current_user_id),
):
    """Books close to the reader's shelf, each with the evidence for it. Needs no API key."""
    db = get_database()
    body, shelf = await recommend(db, user_id, limit, kind)
    background.add_task(enrich, db, shelf, body["recommendations"])
    return body
