from datetime import date
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.enums import QuantityStatus, Unit
from app.schemas.ingredient_proposal import (
    IngredientProposalAlias,
    IngredientProposalCategory,
    IngredientProposalName,
)


class ConfirmNewIngredientRequest(BaseModel):
    """Explicit user confirmation of a researched ingredient plus one inventory item."""

    canonical_name: IngredientProposalName
    category: IngredientProposalCategory | None = None
    default_unit: Unit | None = None
    aliases: list[IngredientProposalAlias] = Field(default_factory=list, max_length=20)
    quantity: Decimal | None = Field(default=None, ge=0)
    unit: Unit | None = None
    quantity_status: QuantityStatus
    expiry_date: date | None = None

    @model_validator(mode="after")
    def validate_quantity_state(self) -> Self:
        if self.quantity_status is QuantityStatus.KNOWN:
            if self.quantity is None or self.unit is None:
                raise ValueError("数量已知时必须同时提供 quantity 和 unit")
        elif self.quantity is not None:
            raise ValueError("数量未知时 quantity 必须为空")
        return self


class IngredientCreatedResponse(BaseModel):
    """The new standard ingredient created by an explicit confirmation."""

    ingredient_id: UUID
    canonical_name: str
    category: str | None = None
    default_unit: Unit | None = None
    aliases: list[str] = Field(default_factory=list)
