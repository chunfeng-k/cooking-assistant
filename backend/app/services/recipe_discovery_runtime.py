from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.providers.deepseek_llm import build_deepseek_llm_client
from app.providers.deepseek_search import build_deepseek_search_client
from app.providers.recipe_llm import LLMRecipeProvider
from app.providers.recipe_web import WebRecipeProvider
from app.repositories import IngredientRepository, RecipeRepository
from app.services.recipe_candidate_validation import RecipeCandidateValidator
from app.services.recipe_discovery import (
    CuratedRecipeProvider,
    OrderedRecipeSourceStrategy,
    RecipeCandidateProvider,
    RecipeDiscoveryService,
)


def build_recipe_discovery_service(session: Session) -> RecipeDiscoveryService:
    """Build the V1 curated -> LLM -> web recipe discovery service."""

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
