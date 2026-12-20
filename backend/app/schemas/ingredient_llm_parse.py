from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.models.enums import Unit

LLMParsedName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]
LLMParsedRawText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class LLMParsedIngredient(BaseModel):
    """One ingredient extracted by the LLM fallback before server-side mapping."""

    raw_text: LLMParsedRawText | None = None
    standard_name: LLMParsedName | None = None
    quantity: Decimal | None = Field(default=None, ge=0)
    unit: Unit | None = None
    amount_text: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def validate_quantity_pair(self) -> Self:
        if self.quantity is not None and self.unit is None:
            raise ValueError("quantity requires unit")
        if self.standard_name is None and self.raw_text is None:
            raise ValueError("standard_name 或 raw_text 至少提供一个")
        return self


class LLMParsedIngredients(BaseModel):
    """The only structured shape accepted from the LLM fallback."""

    items: list[LLMParsedIngredient] = Field(default_factory=list, max_length=20)
