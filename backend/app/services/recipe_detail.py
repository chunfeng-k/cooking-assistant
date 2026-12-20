from uuid import UUID

from sqlalchemy.orm import Session

from app.models.recipe import Recipe
from app.repositories import RecipeRepository
from app.schemas.inventory import format_quantity
from app.schemas.recipe import RecipeDetailIngredient, RecipeDetailResponse
from app.schemas.recipe_discovery import RecipeSourceMetadata


class RecipeDetailService:
    """Read-only recipe detail assembly shared by HTTP and Agent tools."""

    def __init__(self, session: Session) -> None:
        self._recipes = RecipeRepository(session)

    def get(self, recipe_id: UUID) -> RecipeDetailResponse | None:
        """Return a recipe detail response, or None when the recipe does not exist."""

        recipe = self._recipes.get_with_ingredients(recipe_id)
        if recipe is None:
            return None
        return _detail_response(recipe)


def _detail_response(recipe: Recipe) -> RecipeDetailResponse:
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
