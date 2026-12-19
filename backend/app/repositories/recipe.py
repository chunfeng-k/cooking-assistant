from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.models.enums import SourceType, VerificationStatus
from app.models.recipe import Recipe, RecipeIngredient
from app.repositories.base import SqlAlchemyRepository


class RecipeRepository(SqlAlchemyRepository[Recipe]):
    """Data-access operations for recipes."""

    model = Recipe

    def get_by_name_and_source(self, name: str, source_type: SourceType) -> Recipe | None:
        """Find a recipe by its name and source type."""

        statement = select(Recipe).where(
            Recipe.name == name,
            Recipe.source_type == source_type,
        )
        return self.session.scalar(statement)

    def get_by_source_url(self, source_url: str) -> Recipe | None:
        """Find a web-retrieved recipe by its real source URL."""

        statement = select(Recipe).where(
            Recipe.source_type == SourceType.WEB_RETRIEVED,
            Recipe.source_url == source_url,
        )
        return self.session.scalar(statement)

    def get_with_ingredients(self, recipe_id: UUID) -> Recipe | None:
        """Load a recipe together with its ingredient requirements and ingredients."""

        statement = (
            select(Recipe)
            .options(
                selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            )
            .where(Recipe.id == recipe_id)
        )
        return self.session.scalar(statement)

    def list_recommendable_with_ingredients(self) -> list[Recipe]:
        """Load all curated and verified recipes with their ingredient requirements."""

        statement = (
            select(Recipe)
            .options(
                selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            )
            .where(
                Recipe.source_type == SourceType.CURATED,
                Recipe.verification_status == VerificationStatus.VERIFIED,
            )
            .order_by(Recipe.name, Recipe.id)
        )
        return list(self.session.scalars(statement))

    def search_curated(self, query: str, limit: int) -> list[Recipe]:
        """Search verified curated recipes by name or description."""

        statement = (
            select(Recipe)
            .where(
                Recipe.source_type == SourceType.CURATED,
                Recipe.verification_status == VerificationStatus.VERIFIED,
                or_(
                    Recipe.name.icontains(query, autoescape=True),
                    Recipe.description.icontains(query, autoescape=True),
                ),
            )
            .order_by(Recipe.name, Recipe.id)
            .limit(limit)
        )
        return list(self.session.scalars(statement))


class RecipeIngredientRepository(SqlAlchemyRepository[RecipeIngredient]):
    """Data-access operations for recipe ingredient requirements."""

    model = RecipeIngredient

    def list_by_recipe(self, recipe_id: UUID) -> list[RecipeIngredient]:
        """List ingredient requirements for a recipe."""

        statement = select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe_id)
        return list(self.session.scalars(statement))
