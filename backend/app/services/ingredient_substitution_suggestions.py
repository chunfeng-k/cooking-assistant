from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.enums import QuantityStatus
from app.models.user import User, UserInventory
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.ingredient_substitution_llm import (
    IngredientSubstitutionSuggester,
    InventoryCandidateContext,
    MissingIngredientContext,
)
from app.repositories import RecipeRepository
from app.schemas.ingredient_substitution import (
    LLMSubstitutionSuggestionBatch,
    SubstitutionSuggestion,
    SubstitutionSuggestionResponse,
)
from app.schemas.inventory import format_quantity
from app.schemas.recipe_match import RecipeMatchItem
from app.services.inventory import InventoryService
from app.services.recipe_matching import RecipeMatchingService


class IngredientSubstitutionSuggestionService:
    """Ask the optional LLM for available substitutes for missing required ingredients."""

    def __init__(
        self,
        session: Session,
        suggester: IngredientSubstitutionSuggester | None = None,
    ) -> None:
        self._session = session
        self._recipes = RecipeRepository(session)
        self._inventory = InventoryService(session)
        self._suggester = suggester

    def suggest(
        self,
        user: User,
        recipe_id: UUID,
    ) -> SubstitutionSuggestionResponse | None:
        """Return validated suggestions; this read-only path never saves a rule."""

        recipe = self._recipes.get_with_ingredients(recipe_id)
        if recipe is None:
            return None
        match = RecipeMatchingService(self._session).match(user, recipe_id)
        if match is None:
            return None
        response = SubstitutionSuggestionResponse(
            recipe_id=recipe.id,
            recipe_name=recipe.name,
        )
        missing = match.missing_required_ingredients
        if not missing:
            return response.model_copy(update={"message": "没有缺失的必需食材，不需要替代建议。"})
        if self._suggester is None:
            return response.model_copy(
                update={
                    "degraded": True,
                    "message": "AI 替代建议暂不可用，请稍后重试。",
                }
            )

        available_items = [
            item
            for item in self._inventory.list_items(user)
            if item.quantity_status is QuantityStatus.KNOWN
            and item.quantity is not None
            and item.quantity > 0
        ]
        missing_by_id = {item.ingredient_id: item for item in missing}
        candidates_by_id = {
            item.ingredient_id: item
            for item in available_items
            if item.ingredient_id not in missing_by_id
        }
        if not candidates_by_id:
            return response.model_copy(update={"message": "当前库存没有可用于替代的其他食材。"})

        try:
            batch = self._suggester.suggest(
                recipe_name=recipe.name,
                recipe_ingredient_names=[
                    requirement.ingredient.canonical_name for requirement in recipe.ingredients
                ],
                missing=[
                    MissingIngredientContext(
                        ingredient_id=item.ingredient_id,
                        name=item.canonical_name,
                        required_quantity=item.required_quantity,
                        unit=item.unit,
                        amount_text=item.amount_text,
                    )
                    for item in missing
                ],
                candidates=[
                    InventoryCandidateContext(
                        ingredient_id=item.ingredient_id,
                        name=item.ingredient.canonical_name,
                        category=item.ingredient.category,
                        default_unit=item.ingredient.default_unit,
                        inventory_quantity=format_quantity(item.quantity) or "0",
                        inventory_unit=item.unit,
                    )
                    for item in candidates_by_id.values()
                ],
            )
        except DeepSeekLLMError:
            return response.model_copy(
                update={
                    "degraded": True,
                    "message": "AI 替代建议暂不可用，请稍后重试。",
                }
            )

        existing_substitute_ids = {
            item.ingredient_id: {substitute.ingredient_id for substitute in item.substitutes}
            for item in match.substitutable_ingredients
        }
        suggestions = _validated_suggestions(
            batch,
            missing_by_id,
            candidates_by_id,
            existing_substitute_ids,
        )
        if not suggestions:
            return response.model_copy(update={"message": "AI 没有找到合适的替代食材。"})
        return response.model_copy(update={"suggestions": suggestions})


def _validated_suggestions(
    batch: LLMSubstitutionSuggestionBatch,
    missing_by_id: dict[UUID, RecipeMatchItem],
    candidates_by_id: dict[UUID, UserInventory],
    existing_substitute_ids: dict[UUID, set[UUID]],
) -> list[SubstitutionSuggestion]:
    accepted_pairs: set[tuple[UUID, UUID]] = set()
    per_missing_counts: dict[UUID, int] = {}
    suggestions: list[SubstitutionSuggestion] = []

    for candidate in batch.suggestions:
        missing_item = missing_by_id.get(candidate.missing_ingredient_id)
        inventory_item = candidates_by_id.get(candidate.substitute_ingredient_id)
        if missing_item is None or inventory_item is None:
            continue
        if candidate.substitute_ingredient_id in existing_substitute_ids.get(
            candidate.missing_ingredient_id, set()
        ):
            continue
        if per_missing_counts.get(candidate.missing_ingredient_id, 0) >= 3:
            continue
        pair = (candidate.missing_ingredient_id, candidate.substitute_ingredient_id)
        if pair in accepted_pairs:
            continue
        accepted_pairs.add(pair)
        per_missing_counts[candidate.missing_ingredient_id] = (
            per_missing_counts.get(candidate.missing_ingredient_id, 0) + 1
        )
        suggestions.append(
            SubstitutionSuggestion(
                missing_ingredient_id=missing_item.ingredient_id,
                missing_ingredient_name=missing_item.canonical_name,
                required_quantity=missing_item.required_quantity,
                unit=missing_item.unit,
                amount_text=missing_item.amount_text,
                substitute_ingredient_id=inventory_item.ingredient_id,
                substitute_ingredient_name=inventory_item.ingredient.canonical_name,
                inventory_quantity=format_quantity(inventory_item.quantity),
                inventory_unit=inventory_item.unit,
                reason=candidate.reason,
                confidence=candidate.confidence,
            )
        )

    missing_order = {ingredient_id: index for index, ingredient_id in enumerate(missing_by_id)}
    suggestions.sort(
        key=lambda item: (
            missing_order.get(item.missing_ingredient_id, 10**6),
            -item.confidence,
            item.substitute_ingredient_name,
        )
    )
    return suggestions
