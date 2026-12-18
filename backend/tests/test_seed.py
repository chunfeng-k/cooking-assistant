import pytest
from sqlalchemy.orm import Session

from app.models.enums import Unit
from app.repositories import IngredientAliasRepository, IngredientRepository
from app.schemas.seeds import IngredientAliasSeed, IngredientSeed
from app.seed import DEFAULT_SEEDS_DIR, SeedResult, load_ingredient_seeds, seed_ingredients


def test_seed_catalog_contains_supported_ingredients() -> None:
    seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")

    assert len(seeds) >= 50
    assert len({seed.canonical_name for seed in seeds}) == len(seeds)
    assert all(seed.category for seed in seeds)
    assert all(seed.default_unit is not None for seed in seeds)
    assert Unit.PIECE in {seed.default_unit for seed in seeds}


def test_seed_ingredients_is_idempotent_and_normalizes_aliases(db_session: Session) -> None:
    seeds = [
        IngredientSeed(
            canonical_name="测试食材",
            category="测试",
            default_unit=Unit.PIECE,
            aliases=[IngredientAliasSeed(alias="  试验食材  ")],
        )
    ]

    first = seed_ingredients(db_session, seeds)
    assert first == SeedResult(ingredients_created=1, aliases_created=1)

    second = seed_ingredients(db_session, seeds)
    assert second == SeedResult(
        ingredients_updated=1,
        aliases_updated=1,
    )

    ingredient = IngredientRepository(db_session).get_by_canonical_name("测试食材")
    assert ingredient is not None
    assert ingredient.default_unit is Unit.PIECE

    alias = IngredientAliasRepository(db_session).get_by_alias("试验食材", "zh-CN")
    assert alias is not None
    assert alias.ingredient_id == ingredient.id
    assert alias.normalized_alias == "试验食材"


def test_seed_rejects_alias_conflict_between_ingredients(db_session: Session) -> None:
    seeds = [
        IngredientSeed(
            canonical_name="食材甲",
            category="测试",
            default_unit=Unit.GRAM,
            aliases=[IngredientAliasSeed(alias="共用别名")],
        ),
        IngredientSeed(
            canonical_name="食材乙",
            category="测试",
            default_unit=Unit.GRAM,
            aliases=[IngredientAliasSeed(alias="共用别名")],
        ),
    ]

    with pytest.raises(ValueError):
        seed_ingredients(db_session, seeds)

    db_session.rollback()
