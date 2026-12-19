from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.models.enums import QuantityStatus, Unit, enum_values
from app.models.ingredient import Ingredient

if TYPE_CHECKING:
    from app.models.shopping_list import ShoppingList


class User(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """An anonymous V1 user identified only by a hashed session token."""

    __tablename__ = "users"

    display_name: Mapped[str | None] = mapped_column(String(100))
    anonymous_token_hash: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
    )
    token_created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    inventory_items: Mapped[list[UserInventory]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    shopping_lists: Mapped[list[ShoppingList]] = relationship(
        "ShoppingList",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserInventory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One current inventory record per user and ingredient."""

    __tablename__ = "user_inventory"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "ingredient_id",
            name="uq_user_inventory_user_ingredient",
        ),
        CheckConstraint(
            "(quantity_status = 'known' AND quantity IS NOT NULL AND unit IS NOT NULL) "
            "OR (quantity_status = 'unknown' AND quantity IS NULL)",
            name="quantity_state",
        ),
        CheckConstraint(
            "quantity IS NULL OR quantity >= 0",
            name="quantity_nonnegative",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    unit: Mapped[Unit | None] = mapped_column(
        SAEnum(
            Unit,
            name="unit",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        )
    )
    quantity_status: Mapped[QuantityStatus] = mapped_column(
        SAEnum(
            QuantityStatus,
            name="quantity_status",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    expiry_date: Mapped[date | None] = mapped_column(Date)

    user: Mapped[User] = relationship(back_populates="inventory_items")
    ingredient: Mapped[Ingredient] = relationship()
