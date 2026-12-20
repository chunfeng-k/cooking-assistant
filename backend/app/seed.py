from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.database import session_scope
from app.models.enums import ExtractionStatus, SourceType
from app.models.ingredient import Ingredient, IngredientAlias, IngredientSubstitution
from app.models.recipe import Recipe, RecipeIngredient
from app.repositories import (
    IngredientAliasRepository,
    IngredientRepository,
    IngredientSubstitutionRepository,
    RecipeRepository,
)
from app.schemas.seeds import IngredientSeed, IngredientSubstitutionSeed, RecipeSeed
from app.services.aliases import normalize_alias

DEFAULT_SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"
CONFIRMED_INGREDIENTS_FILENAME = "confirmed_ingredients.json"
SUBSTITUTION_SEEDS_FILENAME = "ingredient_substitutions.json"


@dataclass(frozen=True, slots=True)
class SeedResult:
    """Counts of created and updated ingredient seed rows."""

    ingredients_created: int = 0
    ingredients_updated: int = 0
    aliases_created: int = 0
    aliases_updated: int = 0


@dataclass(frozen=True, slots=True)
class SubstitutionSeedResult:
    """Counts of created, updated, and removed ingredient substitution rows."""

    substitutions_created: int = 0
    substitutions_updated: int = 0
    substitutions_deleted: int = 0


@dataclass(frozen=True, slots=True)
class RecipeSeedResult:
    """Counts of created, updated, and removed recipe seed rows."""

    recipes_created: int = 0
    recipes_updated: int = 0
    recipe_ingredients_created: int = 0
    recipe_ingredients_updated: int = 0
    recipe_ingredients_deleted: int = 0


def validate_ingredient_seeds(seeds: Sequence[IngredientSeed]) -> None:
    """Reject duplicate canonical names and alias keys in one catalog."""

    canonical_names = [seed.canonical_name for seed in seeds]
    if len(canonical_names) != len(set(canonical_names)):
        raise ValueError("Ingredient seed catalog contains duplicate canonical names")

    seen_aliases: dict[tuple[str, str], str] = {}
    for seed in seeds:
        for alias_seed in seed.aliases:
            key = (normalize_alias(alias_seed.alias), alias_seed.locale)
            if key in seen_aliases:
                raise ValueError(
                    f"Alias {alias_seed.alias!r} is duplicated between "
                    f"{seen_aliases[key]!r} and {seed.canonical_name!r}"
                )
            seen_aliases[key] = seed.canonical_name


def load_ingredient_seeds(path: Path) -> list[IngredientSeed]:
    """Load and validate the ingredient JSON catalog."""

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Ingredient seed file must contain a JSON list")

    seeds = [IngredientSeed.model_validate(item) for item in raw]
    validate_ingredient_seeds(seeds)
    return seeds


def load_confirmed_ingredient_seeds(path: Path | None = None) -> list[IngredientSeed]:
    """Load user-confirmed ingredient additions persisted by the confirmation API."""

    resolved = path or DEFAULT_SEEDS_DIR / CONFIRMED_INGREDIENTS_FILENAME
    if not resolved.exists():
        return []
    return load_ingredient_seeds(resolved)


def validate_ingredient_substitutions(
    seeds: Sequence[IngredientSubstitutionSeed],
    ingredient_seeds: Sequence[IngredientSeed],
) -> None:
    """Validate references, uniqueness, and direction of substitution seed pairs."""

    known_ingredients = {seed.canonical_name for seed in ingredient_seeds}
    seen_pairs: set[tuple[str, str]] = set()
    for seed in seeds:
        missing = sorted(
            {
                name
                for name in (seed.ingredient, seed.substitute_ingredient)
                if name not in known_ingredients
            }
        )
        if missing:
            raise ValueError(
                "Substitution seed references unknown ingredients: " + ", ".join(missing)
            )
        pair = (seed.ingredient, seed.substitute_ingredient)
        if pair in seen_pairs:
            raise ValueError(
                f"Duplicate substitution seed pair: {seed.ingredient!r} -> "
                f"{seed.substitute_ingredient!r}"
            )
        seen_pairs.add(pair)


def load_substitution_seeds(path: Path) -> list[IngredientSubstitutionSeed]:
    """Load human-reviewable substitution seeds from JSON."""

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Substitution seed file must contain a JSON list")

    return [IngredientSubstitutionSeed.model_validate(item) for item in raw]


def validate_recipe_seeds(seeds: Sequence[RecipeSeed]) -> None:
    """Reject duplicate recipe names in one catalog."""

    names = [seed.name for seed in seeds]
    if len(names) != len(set(names)):
        raise ValueError("Recipe seed catalog contains duplicate recipe names")


def validate_recipe_ingredients(
    recipe_seeds: Sequence[RecipeSeed],
    ingredient_seeds: Sequence[IngredientSeed],
) -> None:
    """Reject recipe ingredients that are missing from the ingredient catalog."""

    known_ingredients = {seed.canonical_name for seed in ingredient_seeds}
    for recipe in recipe_seeds:
        missing = sorted(
            {
                item.ingredient
                for item in recipe.ingredients
                if item.ingredient not in known_ingredients
            }
        )
        if missing:
            raise ValueError(
                f"Recipe {recipe.name!r} references unknown ingredients: {', '.join(missing)}"
            )


def load_recipe_seeds(path: Path) -> list[RecipeSeed]:
    """Load and validate the recipe JSON catalog."""

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Recipe seed file must contain a JSON list")

    seeds = [RecipeSeed.model_validate(item) for item in raw]
    validate_recipe_seeds(seeds)
    return seeds


def seed_ingredients(session: Session, seeds: Sequence[IngredientSeed]) -> SeedResult:
    """Idempotently upsert seed ingredients and their aliases."""

    ingredient_repository = IngredientRepository(session)
    alias_repository = IngredientAliasRepository(session)
    ingredients_created = 0
    ingredients_updated = 0
    aliases_created = 0
    aliases_updated = 0

    for seed in seeds:
        ingredient = ingredient_repository.get_by_canonical_name(seed.canonical_name)
        if ingredient is None:
            ingredient = ingredient_repository.add(
                Ingredient(
                    canonical_name=seed.canonical_name,
                    category=seed.category,
                    default_unit=seed.default_unit,
                )
            )
            ingredients_created += 1
        else:
            ingredient.category = seed.category
            ingredient.default_unit = seed.default_unit
            ingredients_updated += 1

        for alias_seed in seed.aliases:
            normalized_alias = normalize_alias(alias_seed.alias)
            alias = alias_repository.get_by_alias(normalized_alias, alias_seed.locale)
            if alias is None:
                alias_repository.add(
                    IngredientAlias(
                        ingredient_id=ingredient.id,
                        alias=alias_seed.alias,
                        normalized_alias=normalized_alias,
                        locale=alias_seed.locale,
                    )
                )
                aliases_created += 1
            elif alias.ingredient_id != ingredient.id:
                raise ValueError(
                    f"Alias {alias_seed.alias!r} is already assigned to another ingredient"
                )
            else:
                alias.alias = alias_seed.alias
                aliases_updated += 1

        session.flush()

    return SeedResult(
        ingredients_created=ingredients_created,
        ingredients_updated=ingredients_updated,
        aliases_created=aliases_created,
        aliases_updated=aliases_updated,
    )


def seed_substitutions(
    session: Session,
    seeds: Sequence[IngredientSubstitutionSeed],
) -> SubstitutionSeedResult:
    """Idempotently upsert reviewed substitution seeds and reconcile removed pairs."""

    ingredient_repository = IngredientRepository(session)
    substitution_repository = IngredientSubstitutionRepository(session)
    ingredient_cache: dict[str, Ingredient] = {}

    def resolve_ingredient(name: str) -> Ingredient:
        ingredient = ingredient_cache.get(name)
        if ingredient is None:
            ingredient = ingredient_repository.get_by_canonical_name(name)
            if ingredient is None:
                raise ValueError(
                    f"Substitution ingredient {name!r} does not exist; seed ingredients first"
                )
            ingredient_cache[name] = ingredient
        return ingredient

    existing_by_pair = {
        (row.ingredient_id, row.substitute_ingredient_id): row
        for row in substitution_repository.list_all()
    }
    desired_pairs: set[tuple[UUID, UUID]] = set()
    substitutions_created = 0
    substitutions_updated = 0
    substitutions_deleted = 0

    for seed in seeds:
        ingredient = resolve_ingredient(seed.ingredient)
        substitute = resolve_ingredient(seed.substitute_ingredient)
        if ingredient.id == substitute.id:
            raise ValueError("Substitution seed must reference two different ingredients")
        pair = (ingredient.id, substitute.id)
        if pair in desired_pairs:
            raise ValueError(
                f"Duplicate substitution seed pair: {seed.ingredient!r} -> "
                f"{seed.substitute_ingredient!r}"
            )
        desired_pairs.add(pair)
        row = existing_by_pair.get(pair)
        if row is None:
            session.add(
                IngredientSubstitution(
                    ingredient_id=ingredient.id,
                    substitute_ingredient_id=substitute.id,
                    note=seed.note,
                    source_reference=seed.source_reference,
                    is_reviewed=seed.is_reviewed,
                    reviewed_at=seed.reviewed_at,
                    reviewed_by=seed.reviewed_by,
                )
            )
            substitutions_created += 1
            continue
        row.note = seed.note
        row.source_reference = seed.source_reference
        row.is_reviewed = seed.is_reviewed
        row.reviewed_at = seed.reviewed_at
        row.reviewed_by = seed.reviewed_by
        substitutions_updated += 1

    for pair, row in existing_by_pair.items():
        if pair not in desired_pairs:
            session.delete(row)
            substitutions_deleted += 1
    session.flush()
    return SubstitutionSeedResult(
        substitutions_created=substitutions_created,
        substitutions_updated=substitutions_updated,
        substitutions_deleted=substitutions_deleted,
    )


def seed_recipes(session: Session, seeds: Sequence[RecipeSeed]) -> RecipeSeedResult:
    """Idempotently upsert seed recipes and reconcile their ingredient rows."""

    ingredient_repository = IngredientRepository(session)
    recipe_repository = RecipeRepository(session)
    ingredient_ids: dict[str, UUID] = {}
    recipes_created = 0
    recipes_updated = 0
    recipe_ingredients_created = 0
    recipe_ingredients_updated = 0
    recipe_ingredients_deleted = 0

    def resolve_ingredient(name: str) -> UUID:
        if name not in ingredient_ids:
            ingredient = ingredient_repository.get_by_canonical_name(name)
            if ingredient is None:
                raise ValueError(
                    f"Recipe ingredient {name!r} does not exist; seed ingredients first"
                )
            ingredient_ids[name] = ingredient.id
        return ingredient_ids[name]

    for seed in seeds:
        recipe = recipe_repository.get_by_name_and_source(seed.name, SourceType.CURATED)
        if recipe is None:
            recipe = recipe_repository.add(
                Recipe(
                    name=seed.name,
                    source_type=SourceType.CURATED,
                    extraction_status=ExtractionStatus.NOT_APPLICABLE,
                )
            )
            recipes_created += 1
        else:
            recipes_updated += 1

        recipe.description = seed.description
        recipe.cuisine = seed.cuisine
        recipe.difficulty = seed.difficulty
        recipe.cooking_time_minutes = seed.cooking_time_minutes
        recipe.servings = seed.servings
        recipe.source_reference = seed.source_reference
        recipe.source_url = seed.source_url
        recipe.extraction_status = ExtractionStatus.NOT_APPLICABLE
        recipe.verification_status = seed.verification_status
        recipe.reviewed_by = seed.reviewed_by
        recipe.reviewed_at = seed.reviewed_at

        resolved_ingredients = [
            (item, resolve_ingredient(item.ingredient)) for item in seed.ingredients
        ]
        desired_ids = {ingredient_id for _, ingredient_id in resolved_ingredients}

        loaded_recipe = recipe_repository.get_with_ingredients(recipe.id)
        if loaded_recipe is None:
            raise RuntimeError(f"Recipe {seed.name!r} disappeared during seeding")

        existing_by_ingredient: dict[UUID, RecipeIngredient] = {}
        for existing_item in list(loaded_recipe.ingredients):
            if (
                existing_item.ingredient_id not in desired_ids
                or existing_item.ingredient_id in existing_by_ingredient
            ):
                loaded_recipe.ingredients.remove(existing_item)
                recipe_ingredients_deleted += 1
            else:
                existing_by_ingredient[existing_item.ingredient_id] = existing_item

        for item, ingredient_id in resolved_ingredients:
            recipe_ingredient = existing_by_ingredient.get(ingredient_id)
            if recipe_ingredient is None:
                recipe_ingredient = RecipeIngredient(
                    recipe=loaded_recipe,
                    ingredient_id=ingredient_id,
                )
                session.add(recipe_ingredient)
                recipe_ingredients_created += 1
            else:
                recipe_ingredients_updated += 1

            recipe_ingredient.role = item.role
            recipe_ingredient.quantity = item.quantity
            recipe_ingredient.unit = item.unit
            recipe_ingredient.amount_text = item.amount_text
            recipe_ingredient.notes = item.notes

        session.flush()

    return RecipeSeedResult(
        recipes_created=recipes_created,
        recipes_updated=recipes_updated,
        recipe_ingredients_created=recipe_ingredients_created,
        recipe_ingredients_updated=recipe_ingredients_updated,
        recipe_ingredients_deleted=recipe_ingredients_deleted,
    )


def main() -> None:
    """Seed the configured database from the checked-in catalogs."""

    ingredient_seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")
    ingredient_seeds.extend(load_confirmed_ingredient_seeds())
    validate_ingredient_seeds(ingredient_seeds)
    substitution_seeds = load_substitution_seeds(DEFAULT_SEEDS_DIR / SUBSTITUTION_SEEDS_FILENAME)
    validate_ingredient_substitutions(substitution_seeds, ingredient_seeds)
    recipe_seeds = load_recipe_seeds(DEFAULT_SEEDS_DIR / "recipes.json")
    validate_recipe_ingredients(recipe_seeds, ingredient_seeds)

    with session_scope() as session:
        ingredient_result = seed_ingredients(session, ingredient_seeds)
        substitution_result = seed_substitutions(session, substitution_seeds)
        recipe_result = seed_recipes(session, recipe_seeds)

    print(
        "Seeded ingredients: "
        f"created={ingredient_result.ingredients_created}, "
        f"updated={ingredient_result.ingredients_updated}; "
        f"aliases: created={ingredient_result.aliases_created}, "
        f"updated={ingredient_result.aliases_updated}"
    )
    print(
        "Seeded recipes: "
        f"created={recipe_result.recipes_created}, "
        f"updated={recipe_result.recipes_updated}; "
        f"ingredients: created={recipe_result.recipe_ingredients_created}, "
        f"updated={recipe_result.recipe_ingredients_updated}, "
        f"deleted={recipe_result.recipe_ingredients_deleted}"
    )
    print(
        "Seeded substitutions: "
        f"created={substitution_result.substitutions_created}, "
        f"updated={substitution_result.substitutions_updated}, "
        f"deleted={substitution_result.substitutions_deleted}"
    )


if __name__ == "__main__":
    main()
