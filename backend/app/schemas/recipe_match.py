from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import (
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
)

ExplanationText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]


class RecipeMatchStatus(StrEnum):
    """Overall deterministic match outcome for one recipe."""

    READY = "ready"
    ADAPTABLE = "adaptable"
    NEEDS_CONFIRMATION = "needs_confirmation"
    MISSING_REQUIRED = "missing_required"


class RecipeMatchItemStatus(StrEnum):
    """Direct matching outcome for one recipe ingredient requirement."""

    ENOUGH = "enough"
    INSUFFICIENT = "insufficient"
    MISSING = "missing"
    NEEDS_CONFIRMATION = "needs_confirmation"


class RecipeMatchItem(BaseModel):
    """One ingredient requirement with its direct inventory comparison."""

    ingredient_id: UUID
    canonical_name: str
    role: IngredientRole
    status: RecipeMatchItemStatus
    required_quantity: str | None = None
    unit: Unit | None = None
    amount_text: str | None = None
    inventory_quantity: str | None = None
    inventory_unit: Unit | None = None


class SubstituteOption(BaseModel):
    """An available substitute ingredient for a missing required ingredient."""

    ingredient_id: UUID
    canonical_name: str
    inventory_quantity: str | None = None
    inventory_unit: Unit | None = None


class SubstitutableIngredient(RecipeMatchItem):
    """A missing required ingredient with available reviewed substitutes."""

    substitutes: list[SubstituteOption] = Field(default_factory=list)


class RecipeMatchSummary(BaseModel):
    """The shared deterministic match summary for recommendation and detail."""

    id: UUID
    name: str
    source_type: SourceType
    verification_status: VerificationStatus
    match_status: RecipeMatchStatus
    matched_ingredients: list[RecipeMatchItem] = Field(default_factory=list)
    missing_required_ingredients: list[RecipeMatchItem] = Field(default_factory=list)
    missing_seasonings: list[RecipeMatchItem] = Field(default_factory=list)
    missing_optional_ingredients: list[RecipeMatchItem] = Field(default_factory=list)
    needs_confirmation_ingredients: list[RecipeMatchItem] = Field(default_factory=list)
    substitutable_ingredients: list[SubstitutableIngredient] = Field(default_factory=list)
    explanation: str


class RecipeMatchResponse(RecipeMatchSummary):
    """Single-recipe match including its explanation degradation flag."""

    degraded: bool = False


class RecipeExplanationItem(BaseModel):
    """One LLM explanation for one deterministic recipe match summary."""

    recipe_id: UUID
    explanation: ExplanationText


class RecipeExplanationBatch(BaseModel):
    """The only fields the LLM may return for explanation generation."""

    explanations: list[RecipeExplanationItem] = Field(default_factory=list)


class RecipeMatchPreferences(BaseModel):
    """Optional recommendation preferences."""

    max_cooking_time_minutes: int | None = Field(default=None, ge=1)


class RecipeRecommendationRequest(BaseModel):
    """Request for the verified curated recommendation pool."""

    limit: int = Field(default=10, ge=1, le=50)
    preferences: RecipeMatchPreferences | None = None


class RecipeRecommendationResponse(BaseModel):
    """Ordered recipe match summaries and optional explanation degradation."""

    items: list[RecipeMatchSummary] = Field(default_factory=list)
    degraded: bool = False
