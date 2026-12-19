from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.providers.deepseek_llm import build_deepseek_llm_client
from app.providers.deepseek_search import build_deepseek_search_client
from app.providers.recipe_explanation import DeepSeekRecipeExplainer
from app.providers.recipe_llm import LLMRecipeProvider
from app.providers.recipe_web import WebRecipeProvider
from app.repositories import IngredientRepository, RecipeRepository
from app.schemas.inventory import format_quantity
from app.schemas.recipe import RecipeDetailIngredient, RecipeDetailResponse
from app.schemas.recipe_discovery import (
    RecipeDiscoveryQuery,
    RecipeDiscoveryResult,
    RecipeSourceMetadata,
)
from app.schemas.recipe_match import (
    RecipeMatchResponse,
    RecipeRecommendationRequest,
    RecipeRecommendationResponse,
)
from app.services.recipe_candidate_validation import RecipeCandidateValidator
from app.services.recipe_discovery import (
    CuratedRecipeProvider,
    OrderedRecipeSourceStrategy,
    RecipeCandidateProvider,
    RecipeDiscoveryService,
)
from app.services.recipe_matching import RecipeExplainer, RecipeMatchingService

router = APIRouter(prefix="/api/v1", tags=["recipes"])


def get_recipe_discovery_service(session: SessionDep) -> RecipeDiscoveryService:
    """Build the V1 curated -> LLM -> web discovery service."""

    settings = get_settings()
    ingredients = IngredientRepository(session).list_with_aliases()
    standard_names = [ingredient.canonical_name for ingredient in ingredients]
    validator = RecipeCandidateValidator(session)
    model_name = settings.effective_llm_model or "unknown"
    llm_client = build_deepseek_llm_client(settings)
    providers: list[RecipeCandidateProvider] = [
        CuratedRecipeProvider(RecipeRepository(session)),
        LLMRecipeProvider(
            generator=llm_client,
            validator=validator,
            source_reference=(
                f"{settings.effective_llm_provider}:{model_name}:recipe-discovery-v1"
            ),
            standard_ingredient_names=standard_names,
        ),
        WebRecipeProvider(
            search_client=build_deepseek_search_client(settings),
            generator=llm_client,
            validator=validator,
            standard_ingredient_names=standard_names,
        ),
    ]
    return RecipeDiscoveryService(OrderedRecipeSourceStrategy(providers))


RecipeDiscoveryServiceDep = Annotated[
    RecipeDiscoveryService,
    Depends(get_recipe_discovery_service),
]


def get_recipe_explainer() -> RecipeExplainer:
    """Build the optional DeepSeek explanation enhancer for matching endpoints."""

    return DeepSeekRecipeExplainer(build_deepseek_llm_client(get_settings()))


RecipeExplainerDep = Annotated[RecipeExplainer, Depends(get_recipe_explainer)]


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

    recipe = RecipeRepository(session).get_with_ingredients(recipe_id)
    if recipe is None:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        )
    return RecipeDetailResponse(
        id=recipe.id,
        name=recipe.name,
        description=recipe.description,
        cuisine=recipe.cuisine,
        difficulty=recipe.difficulty,
        cooking_time_minutes=recipe.cooking_time_minutes,
        servings=recipe.servings,
        source_type=recipe.source_type,
        verification_status=recipe.verification_status,
        source=RecipeSourceMetadata(
            reference=recipe.source_reference,
            url=recipe.source_url,
            title=recipe.source_title,
            retrieved_at=recipe.retrieved_at,
            extraction_status=recipe.extraction_status,
        ),
        reviewed_by=recipe.reviewed_by,
        reviewed_at=recipe.reviewed_at,
        ingredients=[
            RecipeDetailIngredient(
                ingredient_id=requirement.ingredient_id,
                canonical_name=requirement.ingredient.canonical_name,
                quantity=format_quantity(requirement.quantity),
                unit=requirement.unit,
                amount_text=requirement.amount_text,
                role=requirement.role,
                notes=requirement.notes,
            )
            for requirement in recipe.ingredients
        ],
    )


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
