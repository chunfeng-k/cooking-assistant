from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    ShoppingListItemStatus,
    ShoppingListStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient
from app.models.recipe import Recipe
from app.models.shopping_list import ShoppingList, ShoppingListItem
from app.models.user import User
from app.repositories import (
    IngredientRepository,
    RecipeRepository,
    ShoppingListItemRepository,
    ShoppingListRepository,
    UserRepository,
)


def _user(session: Session) -> User:
    return UserRepository(session).add(User(anonymous_token_hash=uuid4().hex))


def _ingredient(session: Session) -> Ingredient:
    return IngredientRepository(session).add(
        Ingredient(canonical_name=f"采购模型食材-{uuid4().hex}")
    )


def _list(
    session: Session,
    user: User,
    *,
    client_request_id=None,
    recipe: Recipe | None = None,
) -> ShoppingList:
    return ShoppingListRepository(session).add(
        ShoppingList(
            user_id=user.id,
            recipe_id=recipe.id if recipe else None,
            recipe_name_snapshot="测试清单菜谱",
            client_request_id=client_request_id,
            source_servings=2,
            recipe_source_type=SourceType.CURATED,
            recipe_verification_status=VerificationStatus.VERIFIED,
            recipe_servings_snapshot=2,
            optional_suggestions=[],
            status=ShoppingListStatus.ACTIVE,
        )
    )


def test_shopping_list_has_unique_request_id_and_item_constraints() -> None:
    constraint_names = {constraint.name for constraint in ShoppingList.__table__.constraints}
    item_constraint_names = {
        constraint.name for constraint in ShoppingListItem.__table__.constraints
    }

    assert "uq_shopping_list_user_client_request" in constraint_names
    assert "ck_shopping_list_items_item_state" in item_constraint_names
    assert "ck_shopping_list_items_role_required_or_seasoning" in item_constraint_names


def test_duplicate_client_request_id_for_same_user_is_rejected(db_session: Session) -> None:
    user = _user(db_session)
    client_request_id = uuid4()
    _list(db_session, user, client_request_id=client_request_id)

    with pytest.raises(IntegrityError):
        _list(db_session, user, client_request_id=client_request_id)
    db_session.rollback()


def test_needs_confirmation_item_cannot_store_precise_quantity(db_session: Session) -> None:
    user = _user(db_session)
    ingredient = _ingredient(db_session)
    shopping_list = _list(db_session, user)

    with pytest.raises(IntegrityError):
        ShoppingListItemRepository(db_session).add(
            ShoppingListItem(
                shopping_list_id=shopping_list.id,
                ingredient_id=ingredient.id,
                role=IngredientRole.REQUIRED,
                required_quantity=Decimal("1"),
                unit=Unit.GRAM,
                item_status=ShoppingListItemStatus.NEEDS_CONFIRMATION,
            )
        )
    db_session.rollback()


def test_recipe_deletion_keeps_list_snapshot_and_item_cascade_works(db_session: Session) -> None:
    user = _user(db_session)
    ingredient = _ingredient(db_session)
    recipe = RecipeRepository(db_session).add(
        Recipe(
            name=f"快照菜谱-{uuid4().hex}",
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            servings=2,
        )
    )
    shopping_list = _list(db_session, user, recipe=recipe)
    item = ShoppingListItemRepository(db_session).add(
        ShoppingListItem(
            shopping_list_id=shopping_list.id,
            ingredient_id=ingredient.id,
            role=IngredientRole.REQUIRED,
            required_quantity=Decimal("1"),
            unit=Unit.GRAM,
            item_status=ShoppingListItemStatus.TO_BUY,
        )
    )
    list_id = shopping_list.id
    item_id = item.id

    RecipeRepository(db_session).delete(recipe)
    db_session.flush()
    db_session.expire_all()
    loaded = ShoppingListRepository(db_session).get(list_id)
    assert loaded is not None
    assert loaded.recipe_id is None
    assert loaded.recipe_name_snapshot == "测试清单菜谱"

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()
    assert db_session.get(ShoppingList, list_id) is None
    assert db_session.get(ShoppingListItem, item_id) is None


def test_optional_role_is_not_allowed_in_shopping_list_items(db_session: Session) -> None:
    user = _user(db_session)
    ingredient = _ingredient(db_session)
    shopping_list = _list(db_session, user)

    with pytest.raises(IntegrityError):
        ShoppingListItemRepository(db_session).add(
            ShoppingListItem(
                shopping_list_id=shopping_list.id,
                ingredient_id=ingredient.id,
                role=IngredientRole.OPTIONAL,
                required_quantity=Decimal("1"),
                unit=Unit.GRAM,
                item_status=ShoppingListItemStatus.TO_BUY,
            )
        )
    db_session.rollback()
