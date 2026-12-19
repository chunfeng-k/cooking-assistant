from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import cast
from uuid import UUID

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
from app.services.units import base_unit_for, to_base_quantity, unit_dimension

_FOUR_DECIMALS = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class ShoppingRequirement:
    """One recipe ingredient requirement relevant to shopping-list planning."""

    ingredient_id: UUID
    canonical_name: str
    role: IngredientRole
    quantity: Decimal | None
    unit: Unit | None
    amount_text: str | None


@dataclass(frozen=True, slots=True)
class ShoppingRecipe:
    """The recipe data required to plan a shopping list."""

    id: UUID
    name: str
    source_type: SourceType
    verification_status: VerificationStatus
    servings: int | None
    ingredients: Sequence[ShoppingRequirement]


@dataclass(frozen=True, slots=True)
class ShoppingInventory:
    """One current-user inventory amount used for shopping-list planning."""

    quantity: Decimal | None
    unit: Unit | None
    quantity_status: QuantityStatus


@dataclass(frozen=True, slots=True)
class PlannedShoppingItem:
    """One required or seasoning purchase item snapshot."""

    ingredient_id: UUID
    canonical_name: str
    role: IngredientRole
    required_quantity: Decimal | None
    unit: Unit | None
    amount_text: str | None
    item_status: ShoppingListItemStatus
    reason: ShoppingListReason | None


@dataclass(frozen=True, slots=True)
class OptionalSuggestion:
    """One optional ingredient suggestion that is not a purchase item."""

    ingredient_id: UUID
    canonical_name: str
    status: OptionalSuggestionStatus


@dataclass(frozen=True, slots=True)
class ShoppingListPlan:
    """Pure shopping-list calculation output."""

    items: tuple[PlannedShoppingItem, ...]
    optional_suggestions: tuple[OptionalSuggestion, ...]


def plan_shopping_list(
    recipe: ShoppingRecipe,
    inventory_by_ingredient: Mapping[UUID, ShoppingInventory],
    requested_servings: int,
) -> ShoppingListPlan:
    """Calculate missing purchase items and optional suggestions without persistence."""

    if requested_servings < 1:
        raise ValueError("requested_servings must be positive")

    grouped: dict[UUID, list[ShoppingRequirement]] = {}
    for requirement in recipe.ingredients:
        grouped.setdefault(requirement.ingredient_id, []).append(requirement)

    items: list[PlannedShoppingItem] = []
    optional_suggestions: list[OptionalSuggestion] = []
    for requirements in grouped.values():
        purchase_requirements = [
            requirement
            for requirement in requirements
            if requirement.role in (IngredientRole.REQUIRED, IngredientRole.SEASONING)
        ]
        optional_requirements = [
            requirement
            for requirement in requirements
            if requirement.role is IngredientRole.OPTIONAL
        ]
        if purchase_requirements:
            item = _plan_purchase_group(
                recipe,
                purchase_requirements,
                inventory_by_ingredient,
                requested_servings,
            )
            if item is not None:
                items.append(item)
        elif optional_requirements:
            suggestion = _plan_optional_group(
                recipe,
                optional_requirements,
                inventory_by_ingredient,
                requested_servings,
            )
            if suggestion is not None:
                optional_suggestions.append(suggestion)

    return ShoppingListPlan(
        items=tuple(items),
        optional_suggestions=tuple(optional_suggestions),
    )


def _plan_purchase_group(
    recipe: ShoppingRecipe,
    requirements: Sequence[ShoppingRequirement],
    inventory_by_ingredient: Mapping[UUID, ShoppingInventory],
    requested_servings: int,
) -> PlannedShoppingItem | None:
    ingredient_id = requirements[0].ingredient_id
    canonical_name = requirements[0].canonical_name
    role = (
        IngredientRole.REQUIRED
        if any(requirement.role is IngredientRole.REQUIRED for requirement in requirements)
        else IngredientRole.SEASONING
    )
    amount_text = _join_amount_texts(requirements)
    quantitative, _, has_unknown = _classify_requirements(requirements)

    if recipe.verification_status is not VerificationStatus.VERIFIED:
        return _needs_confirmation(
            ingredient_id,
            canonical_name,
            role,
            ShoppingListReason.RECIPE_UNVERIFIED,
            amount_text,
        )
    if recipe.servings is None or recipe.servings <= 0:
        return _needs_confirmation(
            ingredient_id,
            canonical_name,
            role,
            ShoppingListReason.SERVINGS_UNKNOWN,
            amount_text,
        )
    if has_unknown:
        return _needs_confirmation(
            ingredient_id,
            canonical_name,
            role,
            ShoppingListReason.RECIPE_QUANTITY_UNKNOWN,
            amount_text,
        )

    inventory = inventory_by_ingredient.get(ingredient_id)
    if not quantitative:
        if inventory is not None:
            return None
        return PlannedShoppingItem(
            ingredient_id=ingredient_id,
            canonical_name=canonical_name,
            role=role,
            required_quantity=None,
            unit=None,
            amount_text=amount_text,
            item_status=ShoppingListItemStatus.TO_BUY,
            reason=None,
        )

    dimensions = {unit_dimension(cast(Unit, requirement.unit)) for requirement in quantitative}
    if len(dimensions) > 1:
        return _needs_confirmation(
            ingredient_id,
            canonical_name,
            role,
            ShoppingListReason.UNIT_INCOMPATIBLE,
            amount_text,
        )

    ratio = Decimal(requested_servings) / Decimal(recipe.servings)
    required_base = sum(
        (
            to_base_quantity(
                cast(Decimal, requirement.quantity),
                cast(Unit, requirement.unit),
            )
            * ratio
            for requirement in quantitative
        ),
        Decimal("0"),
    )
    if inventory is None:
        missing = required_base
    else:
        dimension = next(iter(dimensions))
        if inventory.unit is None or unit_dimension(inventory.unit) is not dimension:
            return _needs_confirmation(
                ingredient_id,
                canonical_name,
                role,
                ShoppingListReason.UNIT_INCOMPATIBLE,
                amount_text,
            )
        if inventory.quantity_status is not QuantityStatus.KNOWN or inventory.quantity is None:
            return _needs_confirmation(
                ingredient_id,
                canonical_name,
                role,
                ShoppingListReason.INVENTORY_QUANTITY_UNKNOWN,
                amount_text,
            )
        missing = required_base - to_base_quantity(inventory.quantity, inventory.unit)

    rounded_missing = _round_quantity(missing)
    if rounded_missing <= 0:
        return None
    first_unit = quantitative[0].unit
    if first_unit is None:
        return _needs_confirmation(
            ingredient_id,
            canonical_name,
            role,
            ShoppingListReason.RECIPE_QUANTITY_UNKNOWN,
            amount_text,
        )
    return PlannedShoppingItem(
        ingredient_id=ingredient_id,
        canonical_name=canonical_name,
        role=role,
        required_quantity=rounded_missing,
        unit=base_unit_for(first_unit),
        amount_text=None,
        item_status=ShoppingListItemStatus.TO_BUY,
        reason=None,
    )


def _plan_optional_group(
    recipe: ShoppingRecipe,
    requirements: Sequence[ShoppingRequirement],
    inventory_by_ingredient: Mapping[UUID, ShoppingInventory],
    requested_servings: int,
) -> OptionalSuggestion | None:
    ingredient_id = requirements[0].ingredient_id
    canonical_name = requirements[0].canonical_name
    inventory = inventory_by_ingredient.get(ingredient_id)
    if inventory is None:
        return OptionalSuggestion(
            ingredient_id=ingredient_id,
            canonical_name=canonical_name,
            status=OptionalSuggestionStatus.OPTIONAL_MISSING,
        )

    quantitative, _, has_unknown = _classify_requirements(requirements)
    if not quantitative and not has_unknown:
        return None
    if recipe.verification_status is not VerificationStatus.VERIFIED:
        return _optional_needs_confirmation(ingredient_id, canonical_name)
    if recipe.servings is None or recipe.servings <= 0:
        return _optional_needs_confirmation(ingredient_id, canonical_name)
    if has_unknown:
        return _optional_needs_confirmation(ingredient_id, canonical_name)

    dimensions = {unit_dimension(cast(Unit, requirement.unit)) for requirement in quantitative}
    if len(dimensions) > 1:
        return _optional_needs_confirmation(ingredient_id, canonical_name)
    dimension = next(iter(dimensions))
    if (
        inventory.unit is None
        or unit_dimension(inventory.unit) is not dimension
        or inventory.quantity_status is not QuantityStatus.KNOWN
        or inventory.quantity is None
    ):
        return _optional_needs_confirmation(ingredient_id, canonical_name)

    ratio = Decimal(requested_servings) / Decimal(recipe.servings)
    required_base = sum(
        (
            to_base_quantity(
                cast(Decimal, requirement.quantity),
                cast(Unit, requirement.unit),
            )
            * ratio
            for requirement in quantitative
        ),
        Decimal("0"),
    )
    if to_base_quantity(inventory.quantity, inventory.unit) < required_base:
        return OptionalSuggestion(
            ingredient_id=ingredient_id,
            canonical_name=canonical_name,
            status=OptionalSuggestionStatus.OPTIONAL_MISSING,
        )
    return None


def _classify_requirements(
    requirements: Sequence[ShoppingRequirement],
) -> tuple[list[ShoppingRequirement], list[ShoppingRequirement], bool]:
    quantitative: list[ShoppingRequirement] = []
    qualitative: list[ShoppingRequirement] = []
    has_unknown = False
    for requirement in requirements:
        if requirement.quantity is not None and requirement.unit is not None:
            quantitative.append(requirement)
        elif requirement.quantity is None and requirement.amount_text is not None:
            qualitative.append(requirement)
        else:
            has_unknown = True
    return quantitative, qualitative, has_unknown


def _needs_confirmation(
    ingredient_id: UUID,
    canonical_name: str,
    role: IngredientRole,
    reason: ShoppingListReason,
    amount_text: str | None,
) -> PlannedShoppingItem:
    return PlannedShoppingItem(
        ingredient_id=ingredient_id,
        canonical_name=canonical_name,
        role=role,
        required_quantity=None,
        unit=None,
        amount_text=amount_text,
        item_status=ShoppingListItemStatus.NEEDS_CONFIRMATION,
        reason=reason,
    )


def _optional_needs_confirmation(ingredient_id: UUID, canonical_name: str) -> OptionalSuggestion:
    return OptionalSuggestion(
        ingredient_id=ingredient_id,
        canonical_name=canonical_name,
        status=OptionalSuggestionStatus.OPTIONAL_NEEDS_CONFIRMATION,
    )


def _join_amount_texts(requirements: Sequence[ShoppingRequirement]) -> str | None:
    texts = [
        requirement.amount_text
        for requirement in requirements
        if requirement.amount_text is not None
    ]
    if not texts:
        return None
    return "、".join(dict.fromkeys(texts))[:64]


def _round_quantity(value: Decimal) -> Decimal:
    return value.quantize(_FOUR_DECIMALS, rounding=ROUND_HALF_UP)
