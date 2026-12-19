from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.models.enums import (
    IngredientRole,
    ShoppingListItemStatus,
    ShoppingListReason,
    ShoppingListStatus,
    SourceType,
    Unit,
    VerificationStatus,
    enum_values,
)
from app.models.ingredient import Ingredient
from app.models.user import User


class ShoppingList(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A persisted snapshot of one confirmed recipe-to-shopping-list request."""

    __tablename__ = "shopping_lists"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "client_request_id",
            name="uq_shopping_list_user_client_request",
        ),
        CheckConstraint("source_servings > 0", name="source_servings_positive"),
        CheckConstraint(
            "recipe_servings_snapshot IS NULL OR recipe_servings_snapshot > 0",
            name="recipe_servings_positive",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("recipes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipe_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    client_request_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    source_servings: Mapped[int] = mapped_column(Integer, nullable=False)
    recipe_source_type: Mapped[SourceType] = mapped_column(
        SAEnum(
            SourceType,
            name="source_type",
            native_enum=False,
            length=32,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    recipe_verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(
            VerificationStatus,
            name="verification_status",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    recipe_servings_snapshot: Mapped[int | None] = mapped_column(Integer)
    optional_suggestions: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    status: Mapped[ShoppingListStatus] = mapped_column(
        SAEnum(
            ShoppingListStatus,
            name="shopping_list_status",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ShoppingListStatus.ACTIVE,
    )

    user: Mapped[User] = relationship(back_populates="shopping_lists")
    items: Mapped[list[ShoppingListItem]] = relationship(
        back_populates="shopping_list",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ShoppingListItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One missing required or seasoning ingredient snapshot."""

    __tablename__ = "shopping_list_items"
    __table_args__ = (
        CheckConstraint(
            "required_quantity IS NULL OR required_quantity >= 0",
            name="required_quantity_nonnegative",
        ),
        CheckConstraint(
            "required_quantity IS NULL OR unit IS NOT NULL",
            name="required_quantity_unit",
        ),
        CheckConstraint(
            "(item_status = 'to_buy' AND required_quantity IS NOT NULL AND unit IS NOT NULL) "
            "OR (item_status = 'to_buy' AND required_quantity IS NULL AND amount_text IS NOT NULL) "
            "OR (item_status = 'needs_confirmation' AND required_quantity IS NULL)",
            name="item_state",
        ),
        CheckConstraint(
            "role IN ('required', 'seasoning')",
            name="role_required_or_seasoning",
        ),
    )

    shopping_list_id: Mapped[UUID] = mapped_column(
        ForeignKey("shopping_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    role: Mapped[IngredientRole] = mapped_column(
        SAEnum(
            IngredientRole,
            name="ingredient_role",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    required_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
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
    amount_text: Mapped[str | None] = mapped_column(String(64))
    item_status: Mapped[ShoppingListItemStatus] = mapped_column(
        SAEnum(
            ShoppingListItemStatus,
            name="shopping_list_item_status",
            native_enum=False,
            length=24,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    reason: Mapped[ShoppingListReason | None] = mapped_column(
        SAEnum(
            ShoppingListReason,
            name="shopping_list_reason",
            native_enum=False,
            length=32,
            create_constraint=True,
            values_callable=enum_values,
        )
    )
    purchased: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    note: Mapped[str | None] = mapped_column(Text)

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
    ingredient: Mapped[Ingredient] = relationship()
