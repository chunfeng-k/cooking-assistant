from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.ingredient import Ingredient, IngredientAlias, IngredientSubstitution
from app.repositories.base import SqlAlchemyRepository


class IngredientRepository(SqlAlchemyRepository[Ingredient]):
    """Data-access operations for canonical ingredients."""

    model = Ingredient

    def get_by_canonical_name(self, canonical_name: str) -> Ingredient | None:
        """Find an ingredient by its unique canonical name."""

        statement = select(Ingredient).where(Ingredient.canonical_name == canonical_name)
        return self.session.scalar(statement)

    def list_with_aliases(self) -> list[Ingredient]:
        """Load the ingredient dictionary together with all aliases."""

        statement = (
            select(Ingredient)
            .options(selectinload(Ingredient.aliases))
            .order_by(Ingredient.canonical_name)
        )
        return list(self.session.scalars(statement))

    def find_by_alias(self, normalized_alias: str, locale: str) -> Ingredient | None:
        """Find an ingredient by a normalized alias within a locale."""

        statement = (
            select(Ingredient)
            .join(IngredientAlias, IngredientAlias.ingredient_id == Ingredient.id)
            .where(
                IngredientAlias.normalized_alias == normalized_alias,
                IngredientAlias.locale == locale,
            )
        )
        return self.session.scalar(statement)


class IngredientAliasRepository(SqlAlchemyRepository[IngredientAlias]):
    """Data-access operations for ingredient aliases."""

    model = IngredientAlias

    def get_by_alias(self, normalized_alias: str, locale: str) -> IngredientAlias | None:
        """Find an alias by its normalized value and locale."""

        statement = select(IngredientAlias).where(
            IngredientAlias.normalized_alias == normalized_alias,
            IngredientAlias.locale == locale,
        )
        return self.session.scalar(statement)


class IngredientSubstitutionRepository(SqlAlchemyRepository[IngredientSubstitution]):
    """Data-access operations for reviewed ingredient substitutions."""

    model = IngredientSubstitution

    def get_by_pair(
        self,
        ingredient_id: UUID,
        substitute_ingredient_id: UUID,
    ) -> IngredientSubstitution | None:
        """Find a substitution by its directed ingredient pair."""

        statement = select(IngredientSubstitution).where(
            IngredientSubstitution.ingredient_id == ingredient_id,
            IngredientSubstitution.substitute_ingredient_id == substitute_ingredient_id,
        )
        return self.session.scalar(statement)

    def list_all(self) -> list[IngredientSubstitution]:
        """Load every substitution row for seed reconciliation."""

        return list(self.session.scalars(select(IngredientSubstitution)))

    def list_for_ingredient(self, ingredient_id: UUID) -> list[IngredientSubstitution]:
        """List substitutions defined for an ingredient."""

        statement = select(IngredientSubstitution).where(
            IngredientSubstitution.ingredient_id == ingredient_id
        )
        return list(self.session.scalars(statement))

    def list_reviewed(self) -> list[IngredientSubstitution]:
        """Load reviewed substitutions together with their substitute ingredients."""

        statement = (
            select(IngredientSubstitution)
            .options(selectinload(IngredientSubstitution.substitute_ingredient))
            .where(IngredientSubstitution.is_reviewed.is_(True))
        )
        return list(self.session.scalars(statement))
