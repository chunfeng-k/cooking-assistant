from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.models.enums import Unit

SubstitutionReasonText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]
SubstitutionNoteText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]


class LLMSubstitutionCandidate(BaseModel):
    """One LLM-proposed substitution using server-supplied ingredient IDs only."""

    missing_ingredient_id: UUID
    substitute_ingredient_id: UUID
    reason: SubstitutionReasonText
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def reject_self_substitution(self) -> Self:
        if self.missing_ingredient_id == self.substitute_ingredient_id:
            raise ValueError("ingredient cannot substitute itself")
        return self


class LLMSubstitutionSuggestionBatch(BaseModel):
    """The only structured shape accepted from the substitution suggestion model."""

    suggestions: list[LLMSubstitutionCandidate] = Field(default_factory=list, max_length=30)


class SubstitutionSuggestion(BaseModel):
    """A validated, available, not-yet-adopted substitute suggestion."""

    missing_ingredient_id: UUID
    missing_ingredient_name: str
    required_quantity: str | None = None
    unit: Unit | None = None
    amount_text: str | None = None
    substitute_ingredient_id: UUID
    substitute_ingredient_name: str
    inventory_quantity: str | None = None
    inventory_unit: Unit | None = None
    reason: str
    confidence: float = Field(ge=0, le=1)


class SubstitutionSuggestionResponse(BaseModel):
    """AI substitution suggestions for one recipe's missing required ingredients."""

    recipe_id: UUID
    recipe_name: str
    suggestions: list[SubstitutionSuggestion] = Field(default_factory=list)
    degraded: bool = False
    message: str | None = None


class AdoptSubstitutionRequest(BaseModel):
    """Explicit user adoption of one suggested ingredient substitution."""

    ingredient_id: UUID
    substitute_ingredient_id: UUID
    note: SubstitutionNoteText | None = None

    @model_validator(mode="after")
    def reject_self_substitution(self) -> Self:
        if self.ingredient_id == self.substitute_ingredient_id:
            raise ValueError("ingredient cannot substitute itself")
        return self


class AdoptedSubstitutionResponse(BaseModel):
    """The reviewed substitution rule saved after explicit user adoption."""

    ingredient_id: UUID
    ingredient_name: str
    substitute_ingredient_id: UUID
    substitute_ingredient_name: str
    note: str | None = None
    source_reference: str
    reviewed_by: str
    reviewed_at: datetime
