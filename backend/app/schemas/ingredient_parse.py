from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import QuantityStatus, Unit
from app.schemas.ingredient_proposal import IngredientProposal


class IngredientParseStatus(StrEnum):
    """How the parser resolved one ingredient segment."""

    RECOGNIZED = "recognized"
    NEEDS_REVIEW = "needs_review"
    UNRECOGNIZED = "unrecognized"


class IngredientCandidate(BaseModel):
    """An ingredient that could match a parsed name."""

    ingredient_id: UUID
    canonical_name: str


class IngredientParseItem(BaseModel):
    """One parsed ingredient segment."""

    raw_text: str
    ingredient_id: UUID | None = None
    name: str
    canonical_name: str | None = None
    quantity: Decimal | None = None
    unit: Unit | None = None
    amount_text: str | None = None
    quantity_status: QuantityStatus
    status: IngredientParseStatus
    candidates: list[IngredientCandidate] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    proposed_new_ingredient: IngredientProposal | None = None


class IngredientParseRequest(BaseModel):
    """Request to parse free-text ingredient input without writing inventory."""

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class IngredientParseResult(BaseModel):
    """The complete candidate-only parse result."""

    items: list[IngredientParseItem]
    needs_review: bool
    message: str | None = None
