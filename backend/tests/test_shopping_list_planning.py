from decimal import Decimal
from uuid import uuid4

from app.models.enums import (
    IngredientRole,
    OptionalSuggestionStatus,
    QuantityStatus,
    ShoppingListItemStatus,
    ShoppingListReason,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.services.shopping_list_planning import (
    ShoppingInventory,
    ShoppingRecipe,
    ShoppingRequirement,
    plan_shopping_list,
)


def _requirement(
    name: str,
    *,
    role: IngredientRole = IngredientRole.REQUIRED,
    quantity: Decimal | None = None,
    unit: Unit | None = None,
    amount_text: str | None = None,
    ingredient_id=None,
) -> ShoppingRequirement:
    return ShoppingRequirement(
        ingredient_id=ingredient_id or uuid4(),
        canonical_name=name,
        role=role,
        quantity=quantity,
        unit=unit,
        amount_text=amount_text,
    )


def _recipe(
    requirements: list[ShoppingRequirement],
    *,
    servings: int | None = 2,
    verification: VerificationStatus = VerificationStatus.VERIFIED,
) -> ShoppingRecipe:
    return ShoppingRecipe(
        id=uuid4(),
        name="测试采购菜谱",
        source_type=SourceType.CURATED,
        verification_status=verification,
        servings=servings,
        ingredients=tuple(requirements),
    )


def _inventory(
    quantity: Decimal | None,
    unit: Unit | None,
    status: QuantityStatus = QuantityStatus.KNOWN,
) -> ShoppingInventory:
    return ShoppingInventory(
        quantity=quantity,
        unit=unit,
        quantity_status=status,
    )


def test_scaling_uses_base_units_and_returns_missing_quantity() -> None:
    required = _requirement("猪肉", quantity=Decimal("1"), unit=Unit.KILOGRAM)
    recipe = _recipe([required], servings=2)

    plan = plan_shopping_list(
        recipe,
        {required.ingredient_id: _inventory(Decimal("1.2"), Unit.KILOGRAM)},
        requested_servings=3,
    )

    assert len(plan.items) == 1
    item = plan.items[0]
    assert item.item_status is ShoppingListItemStatus.TO_BUY
    assert item.required_quantity == Decimal("300.0000")
    assert item.unit is Unit.GRAM
    assert item.reason is None


def test_sufficient_inventory_excludes_item() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("300"), unit=Unit.GRAM)
    recipe = _recipe([required])

    plan = plan_shopping_list(
        recipe,
        {required.ingredient_id: _inventory(Decimal("1"), Unit.KILOGRAM)},
        requested_servings=2,
    )

    assert plan.items == ()
    assert plan.optional_suggestions == ()


def test_rounding_uses_four_decimal_places() -> None:
    required = _requirement("香料", quantity=Decimal("2"), unit=Unit.GRAM)
    recipe = _recipe([required], servings=3)

    plan = plan_shopping_list(recipe, {}, requested_servings=2)

    assert plan.items[0].required_quantity == Decimal("1.3333")
    assert plan.items[0].unit is Unit.GRAM


def test_unverified_recipe_requires_confirmation_for_all_required_and_seasoning_items() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    seasoning = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("3"),
        unit=Unit.GRAM,
    )
    recipe = _recipe(
        [required, seasoning],
        verification=VerificationStatus.DRAFT,
    )

    plan = plan_shopping_list(
        recipe,
        {
            required.ingredient_id: _inventory(Decimal("10"), Unit.PIECE),
            seasoning.ingredient_id: _inventory(Decimal("100"), Unit.GRAM),
        },
        requested_servings=2,
    )

    assert len(plan.items) == 2
    assert all(item.item_status is ShoppingListItemStatus.NEEDS_CONFIRMATION for item in plan.items)
    assert all(item.reason is ShoppingListReason.RECIPE_UNVERIFIED for item in plan.items)
    assert all(item.required_quantity is None for item in plan.items)


def test_missing_recipe_servings_requires_confirmation() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    recipe = _recipe([required], servings=None)

    plan = plan_shopping_list(recipe, {}, requested_servings=2)

    assert len(plan.items) == 1
    assert plan.items[0].item_status is ShoppingListItemStatus.NEEDS_CONFIRMATION
    assert plan.items[0].reason is ShoppingListReason.SERVINGS_UNKNOWN
    assert plan.items[0].required_quantity is None


def test_unknown_recipe_quantity_requires_confirmation() -> None:
    required = _requirement("香料")
    recipe = _recipe([required])

    plan = plan_shopping_list(recipe, {}, requested_servings=2)

    assert len(plan.items) == 1
    assert plan.items[0].item_status is ShoppingListItemStatus.NEEDS_CONFIRMATION
    assert plan.items[0].reason is ShoppingListReason.RECIPE_QUANTITY_UNKNOWN


def test_inventory_unknown_or_unit_incompatible_requires_confirmation() -> None:
    unknown_inventory = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    incompatible_inventory = _requirement("猪肉", quantity=Decimal("200"), unit=Unit.GRAM)
    recipe = _recipe([unknown_inventory, incompatible_inventory])

    plan = plan_shopping_list(
        recipe,
        {
            unknown_inventory.ingredient_id: _inventory(
                None,
                Unit.PIECE,
                QuantityStatus.UNKNOWN,
            ),
            incompatible_inventory.ingredient_id: _inventory(Decimal("2"), Unit.PIECE),
        },
        requested_servings=2,
    )

    by_id = {item.ingredient_id: item for item in plan.items}
    assert by_id[unknown_inventory.ingredient_id].reason is (
        ShoppingListReason.INVENTORY_QUANTITY_UNKNOWN
    )
    assert by_id[unknown_inventory.ingredient_id].required_quantity is None
    assert by_id[incompatible_inventory.ingredient_id].reason is (
        ShoppingListReason.UNIT_INCOMPATIBLE
    )
    assert by_id[incompatible_inventory.ingredient_id].required_quantity is None


def test_qualitative_requirement_is_to_buy_only_when_inventory_is_absent() -> None:
    present = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        amount_text="适量",
    )
    absent = _requirement(
        "食用油",
        role=IngredientRole.SEASONING,
        amount_text="适量",
    )
    recipe = _recipe([present, absent])

    plan = plan_shopping_list(
        recipe,
        {
            present.ingredient_id: _inventory(
                None,
                None,
                QuantityStatus.UNKNOWN,
            )
        },
        requested_servings=2,
    )

    assert len(plan.items) == 1
    item = plan.items[0]
    assert item.ingredient_id == absent.ingredient_id
    assert item.item_status is ShoppingListItemStatus.TO_BUY
    assert item.required_quantity is None
    assert item.unit is None
    assert item.amount_text == "适量"


def test_duplicate_ingredients_aggregate_in_base_units() -> None:
    first = _requirement("猪肉", quantity=Decimal("200"), unit=Unit.GRAM)
    second = _requirement(
        "猪肉",
        ingredient_id=first.ingredient_id,
        quantity=Decimal("300"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([first, second])

    plan = plan_shopping_list(
        recipe,
        {first.ingredient_id: _inventory(Decimal("200"), Unit.GRAM)},
        requested_servings=2,
    )

    assert len(plan.items) == 1
    assert plan.items[0].required_quantity == Decimal("300.0000")
    assert plan.items[0].unit is Unit.GRAM


def test_duplicate_ingredients_with_incompatible_units_require_confirmation() -> None:
    first = _requirement("鸡蛋", quantity=Decimal("100"), unit=Unit.GRAM)
    second = _requirement(
        "鸡蛋",
        ingredient_id=first.ingredient_id,
        quantity=Decimal("1"),
        unit=Unit.PIECE,
    )
    recipe = _recipe([first, second])

    plan = plan_shopping_list(recipe, {}, requested_servings=2)

    assert len(plan.items) == 1
    assert plan.items[0].item_status is ShoppingListItemStatus.NEEDS_CONFIRMATION
    assert plan.items[0].reason is ShoppingListReason.UNIT_INCOMPATIBLE
    assert plan.items[0].required_quantity is None


def test_sufficient_optional_ingredient_is_not_suggested() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    optional = _requirement(
        "小葱",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("5"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([required, optional], servings=2)

    plan = plan_shopping_list(
        recipe,
        {
            required.ingredient_id: _inventory(Decimal("2"), Unit.PIECE),
            optional.ingredient_id: _inventory(Decimal("10"), Unit.GRAM),
        },
        requested_servings=2,
    )

    assert plan.items == ()
    assert plan.optional_suggestions == ()


def test_optional_suggestion_uses_scaled_requirement() -> None:
    optional = _requirement(
        "小葱",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("100"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([optional], servings=2)

    plan = plan_shopping_list(
        recipe,
        {optional.ingredient_id: _inventory(Decimal("150"), Unit.GRAM)},
        requested_servings=4,
    )

    assert plan.items == ()
    assert plan.optional_suggestions[0].status is OptionalSuggestionStatus.OPTIONAL_MISSING


def test_optional_ingredient_needing_confirmation_is_marked() -> None:
    optional = _requirement(
        "小葱",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("5"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([optional], verification=VerificationStatus.DRAFT)

    plan = plan_shopping_list(
        recipe,
        {optional.ingredient_id: _inventory(Decimal("10"), Unit.GRAM)},
        requested_servings=2,
    )

    assert plan.items == ()
    assert plan.optional_suggestions[0].status is (
        OptionalSuggestionStatus.OPTIONAL_NEEDS_CONFIRMATION
    )
