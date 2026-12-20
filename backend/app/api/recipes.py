from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.providers.deepseek_llm import build_deepseek_llm_client
from app.providers.ingredient_substitution_llm import (
    IngredientSubstitutionSuggester,
    build_ingredient_substitution_suggester,
)
from app.providers.recipe_explanation import DeepSeekRecipeExplainer
from app.schemas.ingredient_substitution import SubstitutionSuggestionResponse
from app.schemas.recipe import RecipeDetailResponse
from app.schemas.recipe_discovery import RecipeDiscoveryQuery, RecipeDiscoveryResult
from app.schemas.recipe_match import (
    RecipeMatchResponse,
    RecipeRecommendationRequest,
    RecipeRecommendationResponse,
)
from app.services.ingredient_substitution_suggestions import (
    IngredientSubstitutionSuggestionService,
)
from app.services.recipe_detail import RecipeDetailService
from app.services.recipe_discovery import RecipeDiscoveryService
from app.services.recipe_discovery_runtime import build_recipe_discovery_service
from app.services.recipe_matching import RecipeExplainer, RecipeMatchingService

router = APIRouter(prefix="/api/v1", tags=["recipes"])


def get_recipe_discovery_service(session: SessionDep) -> RecipeDiscoveryService:
    """Build the V1 curated -> LLM -> web discovery service."""

    return build_recipe_discovery_service(session)


RecipeDiscoveryServiceDep = Annotated[
    RecipeDiscoveryService,
    Depends(get_recipe_discovery_service),
]


def get_recipe_explainer() -> RecipeExplainer:
    """Build the optional DeepSeek explanation enhancer for matching endpoints."""

    return DeepSeekRecipeExplainer(build_deepseek_llm_client(get_settings()))


RecipeExplainerDep = Annotated[RecipeExplainer, Depends(get_recipe_explainer)]


def get_ingredient_substitution_suggester() -> IngredientSubstitutionSuggester | None:
    """Build the optional DeepSeek suggester for missing-ingredient substitutions."""

    return build_ingredient_substitution_suggester(get_settings())


SubstitutionSuggesterDep = Annotated[
    IngredientSubstitutionSuggester | None,
    Depends(get_ingredient_substitution_suggester),
]


@router.post("/recipes/discover", response_model=RecipeDiscoveryResult)
def discover_recipes(
    payload: RecipeDiscoveryQuery,
    _current_user: CurrentUser,
    session: SessionDep,
    service: RecipeDiscoveryServiceDep,
) -> RecipeDiscoveryResult:
    """Discover curated or labeled external recipe candidates."""

    result = service.discover(payload)
    session.commit()
    return result


@router.get("/recipes/{recipe_id}", response_model=RecipeDetailResponse)
def get_recipe(
    recipe_id: UUID,
    _current_user: CurrentUser,
    session: SessionDep,
) -> RecipeDetailResponse:
    """Return one recipe with its ingredients and review/source metadata."""

    detail = RecipeDetailService(session).get(recipe_id)
    if detail is None:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        )
    return detail


@router.post("/recipes/recommend", response_model=RecipeRecommendationResponse)
def recommend_recipes(
    payload: RecipeRecommendationRequest,
    current_user: CurrentUser,
    session: SessionDep,
    explainer: RecipeExplainerDep,
) -> RecipeRecommendationResponse:
    """Recommend curated verified recipes using the current user's inventory."""

    return RecipeMatchingService(session, explainer=explainer).recommend(current_user, payload)


@router.get("/recipes/{recipe_id}/match", response_model=RecipeMatchResponse)
def get_recipe_match(
    recipe_id: UUID,
    current_user: CurrentUser,
    session: SessionDep,
    explainer: RecipeExplainerDep,
) -> RecipeMatchResponse:
    """Return a deterministic match summary for one recipe."""

    match = RecipeMatchingService(session, explainer=explainer).match(current_user, recipe_id)
    if match is None:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        )
    return match


@router.post(
    "/recipes/{recipe_id}/substitution-suggestions",
    response_model=SubstitutionSuggestionResponse,
)
def suggest_ingredient_substitutions(
    recipe_id: UUID,
    current_user: CurrentUser,
    session: SessionDep,
    suggester: SubstitutionSuggesterDep,
) -> SubstitutionSuggestionResponse:
    """Ask the optional LLM for substitutes when required ingredients are missing."""

    result = IngredientSubstitutionSuggestionService(
        session,
        suggester=suggester,
    ).suggest(current_user, recipe_id)
    if result is None:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        )
    return result
