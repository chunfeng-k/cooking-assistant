from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.enums import IngredientRole, SourceType, Unit, VerificationStatus
from app.repositories import (
    IngredientAliasRepository,
    IngredientRepository,
    RecipeRepository,
)
from app.schemas.seeds import (
    IngredientAliasSeed,
    IngredientSeed,
    RecipeIngredientSeed,
    RecipeSeed,
)
from app.seed import (
    DEFAULT_SEEDS_DIR,
    RecipeSeedResult,
    SeedResult,
    load_ingredient_seeds,
    load_recipe_seeds,
    seed_ingredients,
    seed_recipes,
    validate_recipe_ingredients,
)


def test_seed_catalog_contains_supported_ingredients() -> None:
    seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")

    assert len(seeds) >= 50
    assert len({seed.canonical_name for seed in seeds}) == len(seeds)
    assert all(seed.category for seed in seeds)
    assert all(seed.default_unit is not None for seed in seeds)
    assert Unit.PIECE in {seed.default_unit for seed in seeds}


def test_seed_catalog_includes_generic_seasoning_aliases() -> None:
    seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")
    by_name = {seed.canonical_name: seed for seed in seeds}

    assert "油" in {alias.alias for alias in by_name["食用油"].aliases}
    assert "酱油" in {alias.alias for alias in by_name["生抽"].aliases}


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


def test_recipe_catalog_meets_minimum_and_references_known_ingredients() -> None:
    ingredient_seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")
    recipe_seeds = load_recipe_seeds(DEFAULT_SEEDS_DIR / "recipes.json")

    validate_recipe_ingredients(recipe_seeds, ingredient_seeds)

    assert len(ingredient_seeds) >= 50
    assert len(recipe_seeds) >= 20
    assert all(recipe.source_reference for recipe in recipe_seeds)
    assert all(recipe.servings > 0 for recipe in recipe_seeds)
    assert all(recipe.verification_status is VerificationStatus.VERIFIED for recipe in recipe_seeds)
    assert all(recipe.reviewed_by == "chunfeng-k" for recipe in recipe_seeds)
    assert all(recipe.reviewed_at is not None for recipe in recipe_seeds)


def test_full_seed_catalog_is_importable(db_session: Session) -> None:
    ingredient_seeds = load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json")
    recipe_seeds = load_recipe_seeds(DEFAULT_SEEDS_DIR / "recipes.json")
    validate_recipe_ingredients(recipe_seeds, ingredient_seeds)

    seed_ingredients(db_session, ingredient_seeds)
    result = seed_recipes(db_session, recipe_seeds)

    assert result.recipes_created + result.recipes_updated == len(recipe_seeds)
    assert (
        RecipeRepository(db_session).get_by_name_and_source(
            "番茄炒蛋",
            SourceType.CURATED,
        )
        is not None
    )


def test_seed_recipes_is_idempotent_and_reconciles_ingredients(
    db_session: Session,
) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试鸡胸肉",
                category="测试",
                default_unit=Unit.GRAM,
            ),
            IngredientSeed(
                canonical_name="测试酱油",
                category="测试",
                default_unit=Unit.MILLILITER,
            ),
        ],
    )
    recipe_seed = RecipeSeed(
        name="测试菜谱",
        servings=2,
        source_reference="测试来源",
        ingredients=[
            RecipeIngredientSeed(
                ingredient="测试鸡胸肉",
                role=IngredientRole.REQUIRED,
                quantity=Decimal("200"),
                unit=Unit.GRAM,
            ),
            RecipeIngredientSeed(
                ingredient="测试酱油",
                role=IngredientRole.SEASONING,
                amount_text="适量",
            ),
        ],
    )

    first = seed_recipes(db_session, [recipe_seed])
    assert first == RecipeSeedResult(recipes_created=1, recipe_ingredients_created=2)

    second = seed_recipes(db_session, [recipe_seed])
    assert second == RecipeSeedResult(
        recipes_updated=1,
        recipe_ingredients_updated=2,
    )

    recipes = RecipeRepository(db_session)
    recipe = recipes.get_by_name_and_source("测试菜谱", SourceType.CURATED)
    assert recipe is not None
    assert recipe.verification_status is VerificationStatus.DRAFT

    updated_seed = RecipeSeed(
        name="测试菜谱",
        servings=2,
        source_reference="测试来源",
        ingredients=[
            RecipeIngredientSeed(
                ingredient="测试鸡胸肉",
                role=IngredientRole.REQUIRED,
                quantity=Decimal("250"),
                unit=Unit.GRAM,
            )
        ],
    )
    third = seed_recipes(db_session, [updated_seed])
    assert third == RecipeSeedResult(
        recipes_updated=1,
        recipe_ingredients_updated=1,
        recipe_ingredients_deleted=1,
    )

    loaded = recipes.get_with_ingredients(recipe.id)
    assert loaded is not None
    assert len(loaded.ingredients) == 1
    assert loaded.ingredients[0].quantity == Decimal("250")


def test_verified_recipe_requires_reviewer_metadata() -> None:
    ingredient = RecipeIngredientSeed(
        ingredient="测试食材",
        role=IngredientRole.REQUIRED,
        amount_text="适量",
    )

    with pytest.raises(ValidationError):
        RecipeSeed(
            name="未审核菜谱",
            servings=2,
            source_reference="测试来源",
            verification_status=VerificationStatus.VERIFIED,
            ingredients=[ingredient],
        )

    reviewed = RecipeSeed(
        name="已审核菜谱",
        servings=2,
        source_reference="测试来源",
        verification_status=VerificationStatus.VERIFIED,
        reviewed_by="tester",
        reviewed_at="2026-12-18T10:00:00Z",
        ingredients=[ingredient],
    )
    assert reviewed.reviewed_by == "tester"
