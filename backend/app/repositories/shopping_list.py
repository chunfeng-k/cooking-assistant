from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.enums import ShoppingListStatus
from app.models.shopping_list import ShoppingList, ShoppingListItem
from app.repositories.base import SqlAlchemyRepository


class ShoppingListRepository(SqlAlchemyRepository[ShoppingList]):
    """Data-access operations for persisted user shopping lists."""

    model = ShoppingList

    def get_by_user_and_client_request(
        self,
        user_id: UUID,
        client_request_id: UUID,
    ) -> ShoppingList | None:
        """Find one user's previously created list for idempotent creation."""

        statement = (
            select(ShoppingList)
            .options(selectinload(ShoppingList.items).selectinload(ShoppingListItem.ingredient))
            .where(
                ShoppingList.user_id == user_id,
                ShoppingList.client_request_id == client_request_id,
            )
        )
        return self.session.scalar(statement)

    def get_for_user(self, list_id: UUID, user_id: UUID) -> ShoppingList | None:
        """Load a list only when it belongs to the given user."""

        statement = (
            select(ShoppingList)
            .options(selectinload(ShoppingList.items).selectinload(ShoppingListItem.ingredient))
            .where(
                ShoppingList.id == list_id,
                ShoppingList.user_id == user_id,
            )
        )
        return self.session.scalar(statement)

    def list_for_user(
        self,
        user_id: UUID,
        status: ShoppingListStatus | None = None,
    ) -> list[ShoppingList]:
        """List a user's lists with items, optionally filtered by status."""

        statement = (
            select(ShoppingList)
            .options(selectinload(ShoppingList.items).selectinload(ShoppingListItem.ingredient))
            .where(ShoppingList.user_id == user_id)
        )
        if status is not None:
            statement = statement.where(ShoppingList.status == status)
        statement = statement.order_by(ShoppingList.created_at.desc(), ShoppingList.id)
        return list(self.session.scalars(statement))


class ShoppingListItemRepository(SqlAlchemyRepository[ShoppingListItem]):
    """Data-access operations for one user's shopping-list item."""

    model = ShoppingListItem

    def get_for_user(
        self,
        list_id: UUID,
        item_id: UUID,
        user_id: UUID,
    ) -> ShoppingListItem | None:
        """Load one item only when its list belongs to the given user."""

        statement = (
            select(ShoppingListItem)
            .join(ShoppingList, ShoppingList.id == ShoppingListItem.shopping_list_id)
            .options(selectinload(ShoppingListItem.ingredient))
            .where(
                ShoppingListItem.id == item_id,
                ShoppingList.id == list_id,
                ShoppingList.user_id == user_id,
            )
        )
        return self.session.scalar(statement)
