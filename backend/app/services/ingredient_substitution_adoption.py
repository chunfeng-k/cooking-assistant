from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.enums import QuantityStatus
from app.models.user import User
from app.repositories import IngredientRepository
from app.schemas.ingredient_substitution import (
    AdoptedSubstitutionResponse,
    AdoptSubstitutionRequest,
)
from app.schemas.seeds import IngredientSubstitutionSeed
from app.seed import seed_substitutions
from app.services.ingredient_seed_store import ConfirmedIngredientSubstitutionSeedStore
from app.services.inventory import InventoryService


class IngredientSubstitutionNotFoundError(LookupError):
    """Raised when the missing ingredient or substitute does not exist."""


class IngredientSubstitutionUnavailableError(ValueError):
    """Raised when the substitute is not currently usable from the user's inventory."""


class IngredientSubstitutionAdoptionService:
    """Persist a user-adopted substitution as a reviewed seed rule and matching input."""

    def __init__(
        self,
        session: Session,
        seed_store: ConfirmedIngredientSubstitutionSeedStore | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._ingredients = IngredientRepository(session)
        self._inventory = InventoryService(session)
        self._seed_store = seed_store or ConfirmedIngredientSubstitutionSeedStore()
        self._now = now

    def adopt(
        self,
        user: User,
        request: AdoptSubstitutionRequest,
    ) -> AdoptedSubstitutionResponse:
        """Create a reviewed substitution after the user explicitly accepts a suggestion."""

        ingredient = self._ingredients.get(request.ingredient_id)
        substitute = self._ingredients.get(request.substitute_ingredient_id)
        if ingredient is None or substitute is None:
            raise IngredientSubstitutionNotFoundError("食材不存在")
        inventory = {item.ingredient_id: item for item in self._inventory.list_items(user)}.get(
            substitute.id
        )
        if (
            inventory is None
            or inventory.quantity_status is not QuantityStatus.KNOWN
            or inventory.quantity is None
            or inventory.quantity <= 0
        ):
            raise IngredientSubstitutionUnavailableError("替代食材当前不在库存中或数量不可用")

        reviewed_at = self._now()
        seed = IngredientSubstitutionSeed(
            ingredient=ingredient.canonical_name,
            substitute_ingredient=substitute.canonical_name,
            note=request.note,
            source_reference="用户采纳 AI 替代建议",
            is_reviewed=True,
            reviewed_by="匿名会话用户",
            reviewed_at=reviewed_at,
        )
        seeds = self._seed_store.upsert(seed)
        seed_substitutions(self._session, seeds)
        return AdoptedSubstitutionResponse(
            ingredient_id=ingredient.id,
            ingredient_name=ingredient.canonical_name,
            substitute_ingredient_id=substitute.id,
            substitute_ingredient_name=substitute.canonical_name,
            note=request.note,
            source_reference=seed.source_reference or "",
            reviewed_by=seed.reviewed_by or "",
            reviewed_at=reviewed_at,
        )
