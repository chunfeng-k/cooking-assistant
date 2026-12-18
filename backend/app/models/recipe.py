from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
    enum_values,
)
from app.models.ingredient import Ingredient


class Recipe(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A recipe with source provenance and verification status."""

    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint(
            "servings IS NULL OR servings > 0",
            name="servings_positive",
        ),
        CheckConstraint(
            "cooking_time_minutes IS NULL OR cooking_time_minutes > 0",
            name="cooking_time_positive",
        ),
        Index("ix_recipes_source_type_verification", "source_type", "verification_status"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    cuisine: Mapped[str | None] = mapped_column(String(64))
    difficulty: Mapped[str | None] = mapped_column(String(32))
    cooking_time_minutes: Mapped[int | None] = mapped_column(Integer)
    source_type: Mapped[SourceType] = mapped_column(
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
    source_reference: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_title: Mapped[str | None] = mapped_column(String(300))
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    extraction_status: Mapped[ExtractionStatus] = mapped_column(
        SAEnum(
            ExtractionStatus,
            name="extraction_status",
            native_enum=False,
            length=24,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ExtractionStatus.NOT_APPLICABLE,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(
            VerificationStatus,
            name="verification_status",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=VerificationStatus.DRAFT,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(100))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    servings: Mapped[int | None] = mapped_column(Integer)

    ingredients: Mapped[list[RecipeIngredient]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecipeIngredient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One ingredient requirement (required, optional, or seasoning) of a recipe."""

    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        CheckConstraint(
            "quantity IS NULL OR quantity >= 0",
            name="quantity_nonnegative",
        ),
        CheckConstraint(
            "quantity IS NULL OR unit IS NOT NULL",
            name="quantity_unit",
        ),
    )

    recipe_id: Mapped[UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"),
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
    amount_text: Mapped[str | None] = mapped_column(String(64))
    role: Mapped[IngredientRole] = mapped_column(
        SAEnum(
            IngredientRole,
            name="role",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text)

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    ingredient: Mapped[Ingredient] = relationship()
