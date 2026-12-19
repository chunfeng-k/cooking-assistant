from datetime import date, datetime
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.enums import QuantityStatus, Unit


class InventoryItemInput(BaseModel):
    """One explicitly confirmed inventory item to save."""

    ingredient_id: UUID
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


class InventoryBatchRequest(BaseModel):
    """A confirmed batch of inventory upserts for the current user."""

    items: list[InventoryItemInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ingredients(self) -> Self:
        ingredient_ids = [item.ingredient_id for item in self.items]
        if len(ingredient_ids) != len(set(ingredient_ids)):
            raise ValueError("同一批次内不允许重复 ingredient_id")
        return self


class InventoryUpdateRequest(BaseModel):
    """A partial update for one current-user inventory item."""

    quantity: Decimal | None = Field(default=None, ge=0)
    unit: Unit | None = None
    quantity_status: QuantityStatus | None = None
    expiry_date: date | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        fields = self.model_fields_set
        if not fields:
            raise ValueError("至少提供一个可修改字段")

        state_fields = {"quantity", "unit", "quantity_status"}
        provided_state = fields & state_fields
        if provided_state and provided_state != state_fields:
            raise ValueError("修改数量时必须同时提供 quantity、unit、quantity_status")
        if provided_state:
            if self.quantity_status is None:
                raise ValueError("quantity_status 不能为空")
            if self.quantity_status is QuantityStatus.KNOWN:
                if self.quantity is None or self.unit is None:
                    raise ValueError("数量已知时必须同时提供 quantity 和 unit")
            elif self.quantity is not None:
                raise ValueError("数量未知时 quantity 必须为空")
        return self


def format_quantity(value: Decimal | None) -> str | None:
    """Format a stored Numeric quantity without trailing zeroes or exponent notation."""

    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


class InventoryItemResponse(BaseModel):
    """One current inventory item returned to the client."""

    id: UUID
    ingredient_id: UUID
    canonical_name: str
    quantity: str | None
    unit: Unit | None
    quantity_status: QuantityStatus
    expiry_date: date | None
    updated_at: datetime


class InventoryResponse(BaseModel):
    """A list of current inventory items."""

    items: list[InventoryItemResponse]
