from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.enums import SourceType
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

    def get_with_ingredients(self, recipe_id: UUID) -> Recipe | None:
        """Load a recipe together with its ingredient requirements."""

        statement = (
            select(Recipe).options(selectinload(Recipe.ingredients)).where(Recipe.id == recipe_id)
        )
        return self.session.scalar(statement)


class RecipeIngredientRepository(SqlAlchemyRepository[RecipeIngredient]):
    """Data-access operations for recipe ingredient requirements."""

    model = RecipeIngredient

    def list_by_recipe(self, recipe_id: UUID) -> list[RecipeIngredient]:
        """List ingredient requirements for a recipe."""

        statement = select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe_id)
        return list(self.session.scalars(statement))
