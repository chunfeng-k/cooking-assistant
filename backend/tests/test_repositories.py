from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import session_scope
from app.models.enums import (
    IngredientRole,
    QuantityStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient, IngredientAlias, IngredientSubstitution
from app.models.recipe import Recipe, RecipeIngredient
from app.models.user import User, UserInventory
from app.repositories import (
    IngredientAliasRepository,
    IngredientRepository,
    IngredientSubstitutionRepository,
    RecipeIngredientRepository,
    RecipeRepository,
    UserInventoryRepository,
    UserRepository,
)


def add_ingredient(session: Session, name: str | None = None) -> Ingredient:
    canonical_name = name or f"ingredient-{uuid4()}"
    return IngredientRepository(session).add(Ingredient(canonical_name=canonical_name))


def add_user(session: Session) -> User:
    return UserRepository(session).add(User(anonymous_token_hash=uuid4().hex))


def test_ingredient_repository_crud_and_alias_lookup(db_session: Session) -> None:
    ingredients = IngredientRepository(db_session)
    aliases = IngredientAliasRepository(db_session)

    ingredient = ingredients.add(
        Ingredient(canonical_name="番茄", category="vegetable", default_unit=Unit.PIECE)
    )
    alias = aliases.add(
        IngredientAlias(
            ingredient_id=ingredient.id,
            alias="西红柿",
            normalized_alias="西红柿",
            locale="zh-CN",
        )
    )

    assert ingredients.get(ingredient.id) is ingredient
    assert ingredients.get_by_canonical_name("番茄") is ingredient
    assert ingredients.find_by_alias("西红柿", "zh-CN") is ingredient
    assert aliases.get_by_alias("西红柿", "zh-CN") is alias
    assert ingredient in ingredients.list()

    ingredient.category = "fruit"
    db_session.flush()
    assert ingredient.category == "fruit"

    aliases.delete(alias)
    ingredients.delete(ingredient)
    assert ingredients.get(ingredient.id) is None


def test_duplicate_ingredient_name_raises_integrity_error(db_session: Session) -> None:
    ingredients = IngredientRepository(db_session)
    ingredients.add(Ingredient(canonical_name="鸡蛋"))

    with pytest.raises(IntegrityError):
        ingredients.add(Ingredient(canonical_name="鸡蛋"))

    db_session.rollback()


def test_user_and_inventory_repository_crud(db_session: Session) -> None:
    user = add_user(db_session)
    ingredient = add_ingredient(db_session, "鸡蛋")
    inventories = UserInventoryRepository(db_session)
    users = UserRepository(db_session)

    assert users.get_by_token_hash(user.anonymous_token_hash) is user

    inventory = inventories.add(
        UserInventory(
            user_id=user.id,
            ingredient_id=ingredient.id,
            quantity=Decimal("2"),
            unit=Unit.PIECE,
            quantity_status=QuantityStatus.KNOWN,
        )
    )

    assert inventories.get_by_user_and_ingredient(user.id, ingredient.id) is inventory
    assert inventories.list_by_user(user.id) == [inventory]

    inventory.quantity = Decimal("3")
    db_session.flush()
    assert inventory.quantity == Decimal("3")

    inventories.delete(inventory)
    assert inventories.get_by_user_and_ingredient(user.id, ingredient.id) is None


def test_inventory_quantity_state_and_uniqueness_constraints(db_session: Session) -> None:
    user = add_user(db_session)
    ingredient = add_ingredient(db_session)
    inventories = UserInventoryRepository(db_session)

    valid_inventory = inventories.add(
        UserInventory(
            user_id=user.id,
            ingredient_id=ingredient.id,
            quantity=Decimal("1"),
            unit=Unit.GRAM,
            quantity_status=QuantityStatus.KNOWN,
        )
    )
    assert valid_inventory.quantity_status is QuantityStatus.KNOWN

    with pytest.raises(IntegrityError):
        inventories.add(
            UserInventory(
                user_id=user.id,
                ingredient_id=ingredient.id,
                quantity=Decimal("2"),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        )
    db_session.rollback()

    second_ingredient = add_ingredient(db_session)
    with pytest.raises(IntegrityError):
        inventories.add(
            UserInventory(
                user_id=user.id,
                ingredient_id=second_ingredient.id,
                quantity=None,
                unit=None,
                quantity_status=QuantityStatus.KNOWN,
            )
        )
    db_session.rollback()


def test_referenced_ingredient_cannot_be_deleted(db_session: Session) -> None:
    user = add_user(db_session)
    ingredient = add_ingredient(db_session)
    UserInventoryRepository(db_session).add(
        UserInventory(
            user_id=user.id,
            ingredient_id=ingredient.id,
            quantity=Decimal("1"),
            unit=Unit.PIECE,
            quantity_status=QuantityStatus.KNOWN,
        )
    )

    with pytest.raises(IntegrityError):
        IngredientRepository(db_session).delete(ingredient)

    db_session.rollback()


def test_recipe_repository_loads_and_cascades_ingredient_requirements(
    db_session: Session,
) -> None:
    ingredient = add_ingredient(db_session, "鸡胸肉")
    recipes = RecipeRepository(db_session)
    recipe_ingredients = RecipeIngredientRepository(db_session)

    recipe = recipes.add(
        Recipe(
            name="宫保鸡丁",
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            servings=2,
        )
    )
    requirement = RecipeIngredient(
        recipe=recipe,
        ingredient_id=ingredient.id,
        quantity=Decimal("300"),
        unit=Unit.GRAM,
        role=IngredientRole.REQUIRED,
    )
    db_session.add(requirement)
    db_session.flush()

    loaded = recipes.get_with_ingredients(recipe.id)
    assert loaded is recipe
    assert loaded is not None
    assert [item.id for item in loaded.ingredients] == [requirement.id]
    assert recipe_ingredients.list_by_recipe(recipe.id) == [requirement]

    requirement_id = requirement.id
    recipes.delete(recipe)
    db_session.expire_all()
    assert db_session.get(RecipeIngredient, requirement_id) is None


def test_recipe_ingredient_quantity_requires_unit(db_session: Session) -> None:
    ingredient = add_ingredient(db_session)
    recipe = RecipeRepository(db_session).add(
        Recipe(
            name="测试菜谱",
            source_type=SourceType.LLM_GENERATED,
            verification_status=VerificationStatus.DRAFT,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.add(
            RecipeIngredient(
                recipe=recipe,
                ingredient_id=ingredient.id,
                quantity=Decimal("1"),
                unit=None,
                role=IngredientRole.REQUIRED,
            )
        )
        db_session.flush()

    db_session.rollback()


def test_substitution_repository_and_self_substitution_constraint(
    db_session: Session,
) -> None:
    first = add_ingredient(db_session, "鸡胸肉")
    second = add_ingredient(db_session, "鸡腿肉")
    substitutions = IngredientSubstitutionRepository(db_session)

    substitution = substitutions.add(
        IngredientSubstitution(
            ingredient_id=first.id,
            substitute_ingredient_id=second.id,
            note="同等重量替换",
        )
    )

    assert substitution.is_reviewed is False
    assert substitutions.list_for_ingredient(first.id) == [substitution]

    with pytest.raises(IntegrityError):
        substitutions.add(
            IngredientSubstitution(
                ingredient_id=first.id,
                substitute_ingredient_id=first.id,
            )
        )
    db_session.rollback()


def test_session_scope_commits_and_rolls_back() -> None:
    committed_name = f"scope-{uuid4()}"
    with session_scope() as session:
        IngredientRepository(session).add(Ingredient(canonical_name=committed_name))

    with session_scope() as session:
        ingredient = IngredientRepository(session).get_by_canonical_name(committed_name)
        assert ingredient is not None
        ingredient_id = ingredient.id

    with session_scope() as session:
        assert IngredientRepository(session).get(ingredient_id) is not None

    with session_scope() as session:
        ingredient = IngredientRepository(session).get(ingredient_id)
        assert ingredient is not None
        IngredientRepository(session).delete(ingredient)

    with session_scope() as session:
        assert IngredientRepository(session).get(ingredient_id) is None

    rolled_back_name = f"rollback-{uuid4()}"
    with pytest.raises(RuntimeError):
        with session_scope() as session:
            IngredientRepository(session).add(Ingredient(canonical_name=rolled_back_name))
            raise RuntimeError("force rollback")

    with session_scope() as session:
        assert IngredientRepository(session).get_by_canonical_name(rolled_back_name) is None
