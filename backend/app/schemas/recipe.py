from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import IngredientRole, SourceType, Unit, VerificationStatus
from app.schemas.recipe_discovery import RecipeSourceMetadata


class RecipeDetailIngredient(BaseModel):
    """One ingredient requirement returned in a recipe detail response."""

    ingredient_id: UUID
    canonical_name: str
    quantity: str | None = None
    unit: Unit | None = None
    amount_text: str | None = None
    role: IngredientRole
    notes: str | None = None


class RecipeDetailResponse(BaseModel):
    """A recipe's fields, source metadata, review metadata, and ingredient rows."""

    id: UUID
    name: str
    description: str | None = None
    cuisine: str | None = None
    difficulty: str | None = None
    cooking_time_minutes: int | None = None
    servings: int | None = None
    source_type: SourceType
    verification_status: VerificationStatus
    source: RecipeSourceMetadata
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    ingredients: list[RecipeDetailIngredient] = Field(default_factory=list)
