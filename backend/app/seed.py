from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import session_scope
from app.models.ingredient import Ingredient, IngredientAlias
from app.repositories import IngredientAliasRepository, IngredientRepository
from app.schemas.seeds import IngredientSeed
from app.services.aliases import normalize_alias

DEFAULT_SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"


@dataclass(frozen=True, slots=True)
class SeedResult:
    """Counts of created and updated seed rows."""

    ingredients_created: int = 0
    ingredients_updated: int = 0
    aliases_created: int = 0
    aliases_updated: int = 0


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


def main() -> None:
    """Seed the configured database from the checked-in catalog."""

    seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")
    with session_scope() as session:
        result = seed_ingredients(session, seeds)
    print(
        "Seeded ingredients: "
        f"created={result.ingredients_created}, updated={result.ingredients_updated}; "
        f"aliases: created={result.aliases_created}, updated={result.aliases_updated}"
    )


if __name__ == "__main__":
    main()
