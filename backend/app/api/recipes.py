from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.core.exceptions import ApiError
from app.schemas.recipe_match import (
    RecipeMatchResponse,
    RecipeRecommendationRequest,
    RecipeRecommendationResponse,
)
from app.services.recipe_matching import RecipeMatchingService

router = APIRouter(prefix="/api/v1", tags=["recipes"])


@router.post("/recipes/recommend", response_model=RecipeRecommendationResponse)
def recommend_recipes(
    payload: RecipeRecommendationRequest,
    current_user: CurrentUser,
    session: SessionDep,
) -> RecipeRecommendationResponse:
    """Recommend curated verified recipes using the current user's inventory."""

    return RecipeMatchingService(session).recommend(current_user, payload)


@router.get("/recipes/{recipe_id}/match", response_model=RecipeMatchResponse)
def get_recipe_match(
    recipe_id: UUID,
    current_user: CurrentUser,
    session: SessionDep,
) -> RecipeMatchResponse:
    """Return a deterministic match summary for one recipe."""

    match = RecipeMatchingService(session).match(current_user, recipe_id)
    if match is None:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        )
    return match
