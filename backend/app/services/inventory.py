from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.models.user import User, UserInventory
from app.repositories import IngredientRepository, UserInventoryRepository
from app.schemas.inventory import InventoryItemInput, InventoryUpdateRequest


class InventoryValidationError(ValueError):
    """Raised when confirmed inventory input references invalid data."""

    def __init__(self, message: str, details: list[dict[str, str]]) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class InventoryItemNotFoundError(LookupError):
    """Raised when an inventory id is absent or belongs to another user."""


class InventoryService:
    """Own confirmed inventory upserts, reads, updates, and deletes."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._inventory = UserInventoryRepository(session)
        self._ingredients = IngredientRepository(session)

    def save_items(
        self,
        user: User,
        items: Sequence[InventoryItemInput],
    ) -> list[UserInventory]:
        """Upsert confirmed items as final quantities, never accumulating them."""

        ingredients = self._resolve_ingredients(items)
        rows: list[UserInventory] = []
        for item in items:
            ingredient = ingredients[item.ingredient_id]
            entity = self._inventory.get_by_user_and_ingredient(
                user.id,
                item.ingredient_id,
            )
            if entity is None:
                entity = UserInventory(
                    user_id=user.id,
                    ingredient_id=item.ingredient_id,
                    quantity=item.quantity,
                    unit=item.unit,
                    quantity_status=item.quantity_status,
                    expiry_date=item.expiry_date,
                )
                self._session.add(entity)
            else:
                entity.quantity = item.quantity
                entity.unit = item.unit
                entity.quantity_status = item.quantity_status
                if "expiry_date" in item.model_fields_set:
                    entity.expiry_date = item.expiry_date
            entity.ingredient = ingredient
            rows.append(entity)

        self._session.flush()
        for row in rows:
            self._session.refresh(row)
        return rows

    def list_items(self, user: User) -> list[UserInventory]:
        """List the current user's inventory in stable canonical-name order."""

        items = self._inventory.list_by_user(user.id)
        items.sort(
            key=lambda item: (
                item.ingredient.canonical_name,
                str(item.id),
            )
        )
        return items

    def update_item(
        self,
        user: User,
        item_id: UUID,
        request: InventoryUpdateRequest,
    ) -> UserInventory:
        """Update one current-user item while preserving quantity invariants."""

        entity = self._get_owned_item(user, item_id)
        fields = request.model_fields_set
        if "quantity_status" in fields:
            if request.quantity_status is None:
                raise InventoryValidationError(
                    "数量状态不合法",
                    [{"field": "quantity_status", "reason": "quantity_status 不能为空"}],
                )
            entity.quantity = request.quantity
            entity.unit = request.unit
            entity.quantity_status = request.quantity_status
        if "expiry_date" in fields:
            entity.expiry_date = request.expiry_date

        self._session.flush()
        self._session.refresh(entity)
        return entity

    def delete_item(self, user: User, item_id: UUID) -> None:
        """Delete one current-user inventory item if it belongs to that user."""

        entity = self._get_owned_item(user, item_id)
        self._session.delete(entity)
        self._session.flush()

    def _get_owned_item(self, user: User, item_id: UUID) -> UserInventory:
        entity = self._inventory.get(item_id)
        if entity is None or entity.user_id != user.id:
            raise InventoryItemNotFoundError("库存项不存在")
        return entity

    def _resolve_ingredients(
        self,
        items: Sequence[InventoryItemInput],
    ) -> dict[UUID, Ingredient]:
        resolved: dict[UUID, Ingredient] = {}
        missing_details: list[dict[str, str]] = []
        for index, item in enumerate(items):
            if item.ingredient_id in resolved:
                continue
            ingredient = self._ingredients.get(item.ingredient_id)
            if ingredient is None:
                missing_details.append(
                    {
                        "field": f"items[{index}].ingredient_id",
                        "reason": "食材不存在",
                    }
                )
            else:
                resolved[item.ingredient_id] = ingredient
        if missing_details:
            raise InventoryValidationError("库存食材不存在", missing_details)
        return resolved
