from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.models.enums import Unit, enum_values


class Ingredient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A canonical ingredient in the shared dictionary."""

    __tablename__ = "ingredients"

    canonical_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    category: Mapped[str | None] = mapped_column(String(50))
    default_unit: Mapped[Unit | None] = mapped_column(
        SAEnum(
            Unit,
            name="unit",
            native_enum=False,
            length=16,
            create_constraint=True,
            values_callable=enum_values,
        )
    )

    aliases: Mapped[list[IngredientAlias]] = relationship(back_populates="ingredient")
    substitutions: Mapped[list[IngredientSubstitution]] = relationship(
        back_populates="ingredient",
        foreign_keys="IngredientSubstitution.ingredient_id",
    )
    substituted_by: Mapped[list[IngredientSubstitution]] = relationship(
        back_populates="substitute_ingredient",
        foreign_keys="IngredientSubstitution.substitute_ingredient_id",
    )


class IngredientAlias(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A user-facing alias mapped to a canonical ingredient."""

    __tablename__ = "ingredient_aliases"
    __table_args__ = (
        UniqueConstraint(
            "normalized_alias",
            "locale",
            name="uq_ingredient_alias_normalized_locale",
        ),
    )

    ingredient_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    alias: Mapped[str] = mapped_column(String(128), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(128), nullable=False)
    locale: Mapped[str] = mapped_column(String(16), nullable=False)

    ingredient: Mapped[Ingredient] = relationship(back_populates="aliases")


class IngredientSubstitution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A reviewed substitution relationship between two ingredients."""

    __tablename__ = "ingredient_substitutions"
    __table_args__ = (
        UniqueConstraint(
            "ingredient_id",
            "substitute_ingredient_id",
            name="uq_ingredient_substitution_pair",
        ),
        CheckConstraint(
            "ingredient_id <> substitute_ingredient_id",
            name="distinct",
        ),
    )

    ingredient_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    substitute_ingredient_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(Text)
    source_reference: Mapped[str | None] = mapped_column(Text)
    is_reviewed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(String(100))

    ingredient: Mapped[Ingredient] = relationship(
        back_populates="substitutions",
        foreign_keys=[ingredient_id],
    )
    substitute_ingredient: Mapped[Ingredient] = relationship(
        back_populates="substituted_by",
        foreign_keys=[substitute_ingredient_id],
    )
