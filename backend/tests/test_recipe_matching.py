from decimal import Decimal
from uuid import uuid4

from app.models.enums import (
    IngredientRole,
    QuantityStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.schemas.recipe_match import RecipeMatchItemStatus, RecipeMatchStatus
from app.services.recipe_matching import (
    InventoryInput,
    RecipeSnapshot,
    RequirementInput,
    SubstitutionInput,
    match_recipe,
)


def _requirement(
    name: str,
    *,
    role: IngredientRole = IngredientRole.REQUIRED,
    quantity: Decimal | None = None,
    unit: Unit | None = None,
    amount_text: str | None = None,
) -> RequirementInput:
    return RequirementInput(
        ingredient_id=uuid4(),
        canonical_name=name,
        role=role,
        quantity=quantity,
        unit=unit,
        amount_text=amount_text,
    )


def _inventory(
    quantity: Decimal | None,
    unit: Unit | None,
    status: QuantityStatus = QuantityStatus.KNOWN,
) -> InventoryInput:
    return InventoryInput(
        quantity=quantity,
        unit=unit,
        quantity_status=status,
    )


def _recipe(
    requirements: list[RequirementInput],
    *,
    verification: VerificationStatus = VerificationStatus.VERIFIED,
    source_type: SourceType = SourceType.CURATED,
) -> RecipeSnapshot:
    return RecipeSnapshot(
        id=uuid4(),
        name="测试菜谱",
        source_type=source_type,
        verification_status=verification,
        cooking_time_minutes=15,
        ingredients=tuple(requirements),
    )


def _names(items: list) -> list[str]:
    return [item.canonical_name for item in items]


def test_ready_recipe_matches_required_seasoning_and_optional() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("500"), unit=Unit.GRAM)
    seasoning = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("5"),
        unit=Unit.GRAM,
    )
    optional = _requirement(
        "小葱",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("1"),
        unit=Unit.PIECE,
    )
    recipe = _recipe([required, seasoning, optional])
    inventory = {
        required.ingredient_id: _inventory(Decimal("1"), Unit.KILOGRAM),
        seasoning.ingredient_id: _inventory(Decimal("10"), Unit.GRAM),
        optional.ingredient_id: _inventory(Decimal("2"), Unit.PIECE),
    }

    result = match_recipe(recipe, inventory)

    assert result.match_status is RecipeMatchStatus.READY
    assert [item.status for item in result.matched_ingredients] == [
        RecipeMatchItemStatus.ENOUGH,
        RecipeMatchItemStatus.ENOUGH,
        RecipeMatchItemStatus.ENOUGH,
    ]
    assert result.missing_required_ingredients == []
    assert result.missing_seasonings == []
    assert result.missing_optional_ingredients == []
    assert result.needs_confirmation_ingredients == []
    assert result.explanation == "所有必需食材、调味料和可选食材都已满足。"


def test_missing_required_has_priority_over_unknown_inventory() -> None:
    missing = _requirement("鸡胸肉", quantity=Decimal("300"), unit=Unit.GRAM)
    unknown = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("3"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([missing, unknown])
    inventory = {
        unknown.ingredient_id: _inventory(
            None,
            Unit.GRAM,
            QuantityStatus.UNKNOWN,
        )
    }

    result = match_recipe(recipe, inventory)

    assert result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert _names(result.missing_required_ingredients) == ["鸡胸肉"]
    assert result.missing_required_ingredients[0].status is RecipeMatchItemStatus.MISSING
    assert _names(result.needs_confirmation_ingredients) == ["盐"]
    assert result.needs_confirmation_ingredients[0].status is (
        RecipeMatchItemStatus.NEEDS_CONFIRMATION
    )


def test_conversion_within_dimensions_and_unit_incompatibility() -> None:
    mass = _requirement("猪肉", quantity=Decimal("500"), unit=Unit.GRAM)
    volume = _requirement("水", quantity=Decimal("500"), unit=Unit.MILLILITER)
    count = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    recipe = _recipe([mass, volume, count])
    inventory = {
        mass.ingredient_id: _inventory(Decimal("1"), Unit.KILOGRAM),
        volume.ingredient_id: _inventory(Decimal("1"), Unit.LITER),
        count.ingredient_id: _inventory(Decimal("500"), Unit.GRAM),
    }

    result = match_recipe(recipe, inventory)

    assert result.match_status is RecipeMatchStatus.NEEDS_CONFIRMATION
    matched = {item.canonical_name: item for item in result.matched_ingredients}
    assert matched["猪肉"].status is RecipeMatchItemStatus.ENOUGH
    assert matched["水"].status is RecipeMatchItemStatus.ENOUGH
    confirmation = {item.canonical_name: item for item in result.needs_confirmation_ingredients}
    assert confirmation["鸡蛋"].status is RecipeMatchItemStatus.NEEDS_CONFIRMATION


def test_insufficient_quantity_is_missing_required() -> None:
    required = _requirement("猪肉", quantity=Decimal("500"), unit=Unit.GRAM)
    recipe = _recipe([required])

    result = match_recipe(
        recipe,
        {required.ingredient_id: _inventory(Decimal("0.4"), Unit.KILOGRAM)},
    )

    assert result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert result.missing_required_ingredients[0].status is (RecipeMatchItemStatus.INSUFFICIENT)
    assert result.missing_required_ingredients[0].required_quantity == "500"
    assert result.missing_required_ingredients[0].inventory_quantity == "0.4"
    assert result.missing_required_ingredients[0].inventory_unit is Unit.KILOGRAM


def test_missing_and_unknown_optional_items_are_adaptable() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    optional_missing = _requirement(
        "小葱",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("5"),
        unit=Unit.GRAM,
    )
    optional_unknown = _requirement(
        "香菜",
        role=IngredientRole.OPTIONAL,
        quantity=Decimal("5"),
        unit=Unit.GRAM,
    )
    seasoning_missing = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("3"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([required, optional_missing, optional_unknown, seasoning_missing])
    inventory = {
        required.ingredient_id: _inventory(Decimal("2"), Unit.PIECE),
        optional_unknown.ingredient_id: _inventory(
            None,
            Unit.GRAM,
            QuantityStatus.UNKNOWN,
        ),
    }

    result = match_recipe(recipe, inventory)

    assert result.match_status is RecipeMatchStatus.ADAPTABLE
    assert _names(result.missing_optional_ingredients) == ["小葱"]
    assert _names(result.missing_seasonings) == ["盐"]
    assert _names(result.needs_confirmation_ingredients) == ["香菜"]


def test_qualitative_and_unknown_requirements() -> None:
    qualitative_present = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        amount_text="适量",
    )
    qualitative_missing = _requirement(
        "食用油",
        role=IngredientRole.SEASONING,
        amount_text="适量",
    )
    unknown_requirement = _requirement(
        "香料",
        role=IngredientRole.REQUIRED,
        quantity=None,
        unit=None,
        amount_text=None,
    )
    recipe = _recipe([qualitative_present, qualitative_missing, unknown_requirement])
    inventory = {
        qualitative_present.ingredient_id: _inventory(
            None,
            None,
            QuantityStatus.UNKNOWN,
        )
    }

    result = match_recipe(recipe, inventory)

    assert result.match_status is RecipeMatchStatus.NEEDS_CONFIRMATION
    assert _names(result.matched_ingredients) == ["盐"]
    assert _names(result.missing_seasonings) == ["食用油"]
    assert _names(result.needs_confirmation_ingredients) == ["香料"]


def test_unverified_recipe_requires_confirmation_unless_required_item_is_missing() -> None:
    present = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    present_recipe = _recipe(
        [present],
        verification=VerificationStatus.DRAFT,
        source_type=SourceType.LLM_GENERATED,
    )
    present_result = match_recipe(
        present_recipe,
        {present.ingredient_id: _inventory(Decimal("2"), Unit.PIECE)},
    )

    assert present_result.match_status is RecipeMatchStatus.NEEDS_CONFIRMATION
    assert present_result.needs_confirmation_ingredients[0].status is (
        RecipeMatchItemStatus.NEEDS_CONFIRMATION
    )

    missing = _requirement("鸡胸肉", quantity=Decimal("300"), unit=Unit.GRAM)
    missing_recipe = _recipe(
        [missing],
        verification=VerificationStatus.DRAFT,
        source_type=SourceType.WEB_RETRIEVED,
    )
    missing_result = match_recipe(missing_recipe, {})

    assert missing_result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert missing_result.missing_required_ingredients[0].status is (RecipeMatchItemStatus.MISSING)


def test_reviewed_substitute_present_in_inventory_is_adaptable() -> None:
    required = _requirement("牛肉", quantity=Decimal("300"), unit=Unit.GRAM)
    substitute = _requirement("猪肉", quantity=Decimal("300"), unit=Unit.GRAM)
    recipe = _recipe([required])
    inventory = {substitute.ingredient_id: _inventory(Decimal("100"), Unit.GRAM)}
    substitutions = {
        required.ingredient_id: [
            SubstitutionInput(
                ingredient_id=required.ingredient_id,
                substitute_ingredient_id=substitute.ingredient_id,
                substitute_canonical_name="猪肉",
            )
        ]
    }

    result = match_recipe(recipe, inventory, substitutions)

    assert result.match_status is RecipeMatchStatus.ADAPTABLE
    assert _names(result.missing_required_ingredients) == ["牛肉"]
    assert _names(result.substitutable_ingredients) == ["牛肉"]
    assert result.substitutable_ingredients[0].substitutes[0].canonical_name == "猪肉"
    assert result.substitutable_ingredients[0].substitutes[0].inventory_quantity == "100"
    assert result.substitutable_ingredients[0].substitutes[0].inventory_unit is Unit.GRAM


def test_substitute_with_unknown_or_zero_inventory_is_not_available() -> None:
    required = _requirement("牛肉", quantity=Decimal("300"), unit=Unit.GRAM)
    substitute = _requirement("猪肉", quantity=Decimal("300"), unit=Unit.GRAM)
    recipe = _recipe([required])
    substitutions = {
        required.ingredient_id: [
            SubstitutionInput(
                ingredient_id=required.ingredient_id,
                substitute_ingredient_id=substitute.ingredient_id,
                substitute_canonical_name="猪肉",
            )
        ]
    }

    unknown_result = match_recipe(
        recipe,
        {
            substitute.ingredient_id: _inventory(
                None,
                Unit.GRAM,
                QuantityStatus.UNKNOWN,
            )
        },
        substitutions,
    )
    zero_result = match_recipe(
        recipe,
        {substitute.ingredient_id: _inventory(Decimal("0"), Unit.GRAM)},
        substitutions,
    )

    assert unknown_result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert unknown_result.substitutable_ingredients == []
    assert zero_result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert zero_result.substitutable_ingredients == []


def test_no_inventory_marks_required_items_missing() -> None:
    required = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    seasoning = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("3"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([required, seasoning])

    result = match_recipe(recipe, {})

    assert result.match_status is RecipeMatchStatus.MISSING_REQUIRED
    assert _names(result.missing_required_ingredients) == ["鸡蛋"]
    assert _names(result.missing_seasonings) == ["盐"]


def test_required_confirmation_has_priority_over_adaptables() -> None:
    unknown = _requirement("鸡蛋", quantity=Decimal("2"), unit=Unit.PIECE)
    seasoning_missing = _requirement(
        "盐",
        role=IngredientRole.SEASONING,
        quantity=Decimal("3"),
        unit=Unit.GRAM,
    )
    recipe = _recipe([unknown, seasoning_missing])

    result = match_recipe(
        recipe,
        {
            unknown.ingredient_id: _inventory(
                None,
                Unit.PIECE,
                QuantityStatus.UNKNOWN,
            )
        },
    )

    assert result.match_status is RecipeMatchStatus.NEEDS_CONFIRMATION
    assert _names(result.needs_confirmation_ingredients) == ["鸡蛋"]
    assert _names(result.missing_seasonings) == ["盐"]
