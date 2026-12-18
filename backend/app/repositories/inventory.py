from uuid import UUID

from sqlalchemy import select

from app.models.user import UserInventory
from app.repositories.base import SqlAlchemyRepository


class UserInventoryRepository(SqlAlchemyRepository[UserInventory]):
    """Data-access operations for per-user inventory."""

    model = UserInventory

    def list_by_user(self, user_id: UUID) -> list[UserInventory]:
        """List all inventory records belonging to a user."""

        statement = select(UserInventory).where(UserInventory.user_id == user_id)
        return list(self.session.scalars(statement))

    def get_by_user_and_ingredient(
        self,
        user_id: UUID,
        ingredient_id: UUID,
    ) -> UserInventory | None:
        """Find a user's single inventory record for an ingredient."""

        statement = select(UserInventory).where(
            UserInventory.user_id == user_id,
            UserInventory.ingredient_id == ingredient_id,
        )
        return self.session.scalar(statement)
