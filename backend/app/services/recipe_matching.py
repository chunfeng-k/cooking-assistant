from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.enums import (
    IngredientRole,
    QuantityStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.recipe import Recipe
from app.models.user import User
from app.repositories import IngredientSubstitutionRepository, RecipeRepository
from app.schemas.inventory import format_quantity
from app.schemas.recipe_match import (
    RecipeMatchItem,
    RecipeMatchItemStatus,
    RecipeMatchPreferences,
    RecipeMatchResponse,
    RecipeMatchStatus,
    RecipeMatchSummary,
    RecipeRecommendationRequest,
    RecipeRecommendationResponse,
    SubstitutableIngredient,
    SubstituteOption,
)
from app.services.inventory import InventoryService
from app.services.units import to_base_quantity, unit_dimension

_MATCH_STATUS_ORDER: dict[RecipeMatchStatus, int] = {
    RecipeMatchStatus.READY: 0,
    RecipeMatchStatus.ADAPTABLE: 1,
    RecipeMatchStatus.NEEDS_CONFIRMATION: 2,
    RecipeMatchStatus.MISSING_REQUIRED: 3,
}


@dataclass(frozen=True, slots=True)
class RequirementInput:
    """One recipe requirement independent of SQLAlchemy."""

    ingredient_id: UUID
    canonical_name: str
    role: IngredientRole
    quantity: Decimal | None
    unit: Unit | None
    amount_text: str | None


@dataclass(frozen=True, slots=True)
class InventoryInput:
    """One current-user inventory quantity independent of SQLAlchemy."""

    quantity: Decimal | None
    unit: Unit | None
    quantity_status: QuantityStatus


@dataclass(frozen=True, slots=True)
class SubstitutionInput:
    """One reviewed substitution rule."""

    ingredient_id: UUID
    substitute_ingredient_id: UUID
    substitute_canonical_name: str


@dataclass(frozen=True, slots=True)
class RecipeSnapshot:
    """Recipe data required for deterministic matching."""

    id: UUID
    name: str
    source_type: SourceType
    verification_status: VerificationStatus
    cooking_time_minutes: int | None
    ingredients: Sequence[RequirementInput]


def match_recipe(
    recipe: RecipeSnapshot,
    inventory_by_ingredient: Mapping[UUID, InventoryInput],
    substitutions_by_ingredient: Mapping[UUID, Sequence[SubstitutionInput]] | None = None,
) -> RecipeMatchSummary:
    """Match one recipe against inventory without LLM or database access."""

    substitutions = substitutions_by_ingredient or {}
    trusted_quantities = recipe.verification_status is VerificationStatus.VERIFIED
    matched: list[RecipeMatchItem] = []
    missing_required: list[RecipeMatchItem] = []
    missing_seasonings: list[RecipeMatchItem] = []
    missing_optional: list[RecipeMatchItem] = []
    needs_confirmation: list[RecipeMatchItem] = []

    for requirement in recipe.ingredients:
        inventory = inventory_by_ingredient.get(requirement.ingredient_id)
        item_status = _direct_item_status(requirement, inventory, trusted_quantities)
        item = _build_item(requirement, inventory, item_status)
        if item_status is RecipeMatchItemStatus.ENOUGH:
            matched.append(item)
        elif item_status is RecipeMatchItemStatus.NEEDS_CONFIRMATION:
            needs_confirmation.append(item)
        elif requirement.role is IngredientRole.REQUIRED:
            missing_required.append(item)
        elif requirement.role is IngredientRole.SEASONING:
            missing_seasonings.append(item)
        else:
            missing_optional.append(item)

    substitutable = _substitutable_items(
        missing_required,
        substitutions,
        inventory_by_ingredient,
    )
    match_status = _overall_status(
        recipe,
        missing_required,
        missing_seasonings,
        missing_optional,
        needs_confirmation,
        substitutable,
    )
    return RecipeMatchSummary(
        id=recipe.id,
        name=recipe.name,
        source_type=recipe.source_type,
        verification_status=recipe.verification_status,
        match_status=match_status,
        matched_ingredients=matched,
        missing_required_ingredients=missing_required,
        missing_seasonings=missing_seasonings,
        missing_optional_ingredients=missing_optional,
        needs_confirmation_ingredients=needs_confirmation,
        substitutable_ingredients=substitutable,
        explanation=_explanation(
            recipe,
            match_status,
            missing_required,
            missing_seasonings,
            missing_optional,
            needs_confirmation,
            substitutable,
        ),
    )


def _direct_item_status(
    requirement: RequirementInput,
    inventory: InventoryInput | None,
    trusted_quantities: bool,
) -> RecipeMatchItemStatus:
    if requirement.quantity is None and requirement.amount_text is not None:
        return (
            RecipeMatchItemStatus.ENOUGH if inventory is not None else RecipeMatchItemStatus.MISSING
        )
    if requirement.quantity is None or requirement.unit is None:
        return RecipeMatchItemStatus.NEEDS_CONFIRMATION
    if inventory is None:
        return RecipeMatchItemStatus.MISSING
    if not trusted_quantities:
        return RecipeMatchItemStatus.NEEDS_CONFIRMATION
    if (
        inventory.quantity_status is not QuantityStatus.KNOWN
        or inventory.quantity is None
        or inventory.unit is None
    ):
        return RecipeMatchItemStatus.NEEDS_CONFIRMATION
    if unit_dimension(requirement.unit) is not unit_dimension(inventory.unit):
        return RecipeMatchItemStatus.NEEDS_CONFIRMATION
    required_quantity = to_base_quantity(requirement.quantity, requirement.unit)
    inventory_quantity = to_base_quantity(inventory.quantity, inventory.unit)
    if inventory_quantity >= required_quantity:
        return RecipeMatchItemStatus.ENOUGH
    return RecipeMatchItemStatus.INSUFFICIENT


def _build_item(
    requirement: RequirementInput,
    inventory: InventoryInput | None,
    status: RecipeMatchItemStatus,
) -> RecipeMatchItem:
    return RecipeMatchItem(
        ingredient_id=requirement.ingredient_id,
        canonical_name=requirement.canonical_name,
        role=requirement.role,
        status=status,
        required_quantity=(
            format_quantity(requirement.quantity) if requirement.quantity is not None else None
        ),
        unit=requirement.unit,
        amount_text=requirement.amount_text,
        inventory_quantity=(
            format_quantity(inventory.quantity)
            if inventory is not None and inventory.quantity is not None
            else None
        ),
        inventory_unit=inventory.unit if inventory is not None else None,
    )


def _substitutable_items(
    missing_required: Sequence[RecipeMatchItem],
    substitutions_by_ingredient: Mapping[UUID, Sequence[SubstitutionInput]],
    inventory_by_ingredient: Mapping[UUID, InventoryInput],
) -> list[SubstitutableIngredient]:
    substitutable: list[SubstitutableIngredient] = []
    for item in missing_required:
        options: list[SubstituteOption] = []
        seen: set[UUID] = set()
        for substitution in substitutions_by_ingredient.get(item.ingredient_id, ()):
            if substitution.substitute_ingredient_id in seen:
                continue
            seen.add(substitution.substitute_ingredient_id)
            substitute_inventory = inventory_by_ingredient.get(
                substitution.substitute_ingredient_id
            )
            if not _substitute_available(substitute_inventory):
                continue
            options.append(
                SubstituteOption(
                    ingredient_id=substitution.substitute_ingredient_id,
                    canonical_name=substitution.substitute_canonical_name,
                    inventory_quantity=(
                        format_quantity(substitute_inventory.quantity)
                        if substitute_inventory is not None
                        else None
                    ),
                    inventory_unit=(
                        substitute_inventory.unit if substitute_inventory is not None else None
                    ),
                )
            )
        if options:
            options.sort(key=lambda option: (option.canonical_name, str(option.ingredient_id)))
            substitutable.append(
                SubstitutableIngredient(
                    **item.model_dump(),
                    substitutes=options,
                )
            )
    return substitutable


def _substitute_available(inventory: InventoryInput | None) -> bool:
    return (
        inventory is not None
        and inventory.quantity_status is QuantityStatus.KNOWN
        and inventory.quantity is not None
        and inventory.quantity > 0
    )


def _overall_status(
    recipe: RecipeSnapshot,
    missing_required: Sequence[RecipeMatchItem],
    missing_seasonings: Sequence[RecipeMatchItem],
    missing_optional: Sequence[RecipeMatchItem],
    needs_confirmation: Sequence[RecipeMatchItem],
    substitutable: Sequence[SubstitutableIngredient],
) -> RecipeMatchStatus:
    covered_missing_required = {item.ingredient_id for item in substitutable}
    has_uncovered_missing_required = any(
        item.ingredient_id not in covered_missing_required for item in missing_required
    )
    has_required_or_seasoning_confirmation = any(
        item.role in (IngredientRole.REQUIRED, IngredientRole.SEASONING)
        for item in needs_confirmation
    )
    has_optional_confirmation = any(
        item.role is IngredientRole.OPTIONAL for item in needs_confirmation
    )

    if has_uncovered_missing_required:
        status = RecipeMatchStatus.MISSING_REQUIRED
    elif has_required_or_seasoning_confirmation:
        status = RecipeMatchStatus.NEEDS_CONFIRMATION
    elif substitutable or missing_seasonings or missing_optional or has_optional_confirmation:
        status = RecipeMatchStatus.ADAPTABLE
    else:
        status = RecipeMatchStatus.READY

    if recipe.verification_status is not VerificationStatus.VERIFIED and status is not (
        RecipeMatchStatus.MISSING_REQUIRED
    ):
        return RecipeMatchStatus.NEEDS_CONFIRMATION
    return status


def _explanation(
    recipe: RecipeSnapshot,
    match_status: RecipeMatchStatus,
    missing_required: Sequence[RecipeMatchItem],
    missing_seasonings: Sequence[RecipeMatchItem],
    missing_optional: Sequence[RecipeMatchItem],
    needs_confirmation: Sequence[RecipeMatchItem],
    substitutable: Sequence[SubstitutableIngredient],
) -> str:
    if match_status is RecipeMatchStatus.MISSING_REQUIRED:
        parts = [f"缺少必需食材：{'、'.join(item.canonical_name for item in missing_required)}"]
        if substitutable:
            parts.append("其中部分缺失项有可用替代食材")
        if needs_confirmation:
            parts.append("另有需要确认的食材")
        return "；".join(parts) + "。"

    if match_status is RecipeMatchStatus.NEEDS_CONFIRMATION:
        if recipe.verification_status is not VerificationStatus.VERIFIED:
            return "菜谱尚未人工审核，无法确认精确匹配结果。"
        names = "、".join(item.canonical_name for item in needs_confirmation)
        return f"以下食材或用量需要确认：{names}。" if names else "存在需要确认的食材用量。"

    if match_status is RecipeMatchStatus.ADAPTABLE:
        parts = []
        if substitutable:
            parts.append("部分必需食材可用已审核的替代食材")
        if missing_seasonings:
            parts.append(
                f"缺少调味料：{'、'.join(item.canonical_name for item in missing_seasonings)}"
            )
        if missing_optional:
            parts.append(
                f"缺少可选食材：{'、'.join(item.canonical_name for item in missing_optional)}"
            )
        optional_confirmation = [
            item for item in needs_confirmation if item.role is IngredientRole.OPTIONAL
        ]
        if optional_confirmation:
            optional_names = "、".join(item.canonical_name for item in optional_confirmation)
            parts.append(f"部分可选食材需要确认：{optional_names}")
        return "；".join(parts) + "。"

    return "所有必需食材、调味料和可选食材都已满足。"


@dataclass(frozen=True, slots=True)
class RecipeExplanationResult:
    """LLM explanation text keyed by recipe id plus an explicit degradation flag."""

    explanations: Mapping[UUID, str]
    degraded: bool


class RecipeExplainer(Protocol):
    """Optional natural-language enhancer for deterministic match explanations."""

    def explain(self, summaries: Sequence[RecipeMatchSummary]) -> RecipeExplanationResult:
        """Return explanation text for some or all supplied summaries."""


class RecipeMatchingService:
    """Load current-user inventory and match curated or single recipes deterministically."""

    def __init__(
        self,
        session: Session,
        explainer: RecipeExplainer | None = None,
    ) -> None:
        self._recipes = RecipeRepository(session)
        self._substitutions = IngredientSubstitutionRepository(session)
        self._inventory = InventoryService(session)
        self._explainer = explainer

    def recommend(
        self,
        user: User,
        request: RecipeRecommendationRequest,
    ) -> RecipeRecommendationResponse:
        """Return curated verified recipes ordered by match status and name."""

        recipes = self._recipes.list_recommendable_with_ingredients()
        preferences: RecipeMatchPreferences | None = request.preferences
        if preferences and preferences.max_cooking_time_minutes is not None:
            max_time = preferences.max_cooking_time_minutes
            recipes = [
                recipe
                for recipe in recipes
                if recipe.cooking_time_minutes is not None
                and recipe.cooking_time_minutes <= max_time
            ]

        inventory = self._inventory_snapshot(user)
        substitutions = self._substitution_snapshot()
        summaries = [
            match_recipe(self._snapshot(recipe), inventory, substitutions) for recipe in recipes
        ]
        summaries.sort(
            key=lambda summary: (
                _MATCH_STATUS_ORDER[summary.match_status],
                summary.name,
                str(summary.id),
            )
        )
        items, degraded = self._apply_explanations(summaries[: request.limit])
        return RecipeRecommendationResponse(items=items, degraded=degraded)

    def match(self, user: User, recipe_id: UUID) -> RecipeMatchResponse | None:
        """Return one recipe match summary, or None when the recipe does not exist."""

        recipe = self._recipes.get_with_ingredients(recipe_id)
        if recipe is None:
            return None
        summary = match_recipe(
            self._snapshot(recipe),
            self._inventory_snapshot(user),
            self._substitution_snapshot(),
        )
        items, degraded = self._apply_explanations([summary])
        return RecipeMatchResponse(**items[0].model_dump(), degraded=degraded)

    def _apply_explanations(
        self,
        summaries: Sequence[RecipeMatchSummary],
    ) -> tuple[list[RecipeMatchSummary], bool]:
        if self._explainer is None or not summaries:
            return list(summaries), False
        result = self._explainer.explain(summaries)
        items: list[RecipeMatchSummary] = []
        for summary in summaries:
            explanation = result.explanations.get(summary.id)
            if explanation:
                items.append(summary.model_copy(update={"explanation": explanation}))
            else:
                items.append(summary)
        return items, result.degraded

    def _inventory_snapshot(self, user: User) -> dict[UUID, InventoryInput]:
        return {
            item.ingredient_id: InventoryInput(
                quantity=item.quantity,
                unit=item.unit,
                quantity_status=item.quantity_status,
            )
            for item in self._inventory.list_items(user)
        }

    def _substitution_snapshot(self) -> dict[UUID, list[SubstitutionInput]]:
        substitutions: dict[UUID, list[SubstitutionInput]] = {}
        for substitution in self._substitutions.list_reviewed():
            substitutions.setdefault(substitution.ingredient_id, []).append(
                SubstitutionInput(
                    ingredient_id=substitution.ingredient_id,
                    substitute_ingredient_id=substitution.substitute_ingredient_id,
                    substitute_canonical_name=substitution.substitute_ingredient.canonical_name,
                )
            )
        return substitutions

    @staticmethod
    def _snapshot(recipe: Recipe) -> RecipeSnapshot:
        return RecipeSnapshot(
            id=recipe.id,
            name=recipe.name,
            source_type=recipe.source_type,
            verification_status=recipe.verification_status,
            cooking_time_minutes=recipe.cooking_time_minutes,
            ingredients=tuple(
                RequirementInput(
                    ingredient_id=requirement.ingredient_id,
                    canonical_name=requirement.ingredient.canonical_name,
                    role=requirement.role,
                    quantity=requirement.quantity,
                    unit=requirement.unit,
                    amount_text=requirement.amount_text,
                )
                for requirement in recipe.ingredients
            ),
        )
