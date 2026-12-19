from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import ExtractionStatus, SourceType, VerificationStatus


class RecipeSourceMetadata(BaseModel):
    """Source metadata attached to a recipe discovery candidate."""

    reference: str | None = None
    url: str | None = None
    title: str | None = None
    retrieved_at: datetime | None = None
    extraction_status: ExtractionStatus = ExtractionStatus.NOT_APPLICABLE


class RecipeCandidate(BaseModel):
    """A candidate summary returned by recipe discovery."""

    id: UUID | None = None
    name: str
    source_type: SourceType
    verification_status: VerificationStatus
    source: RecipeSourceMetadata
    warning: str | None = None
    pending_ingredients: list[str] = Field(default_factory=list)


class RecipeDiscoveryQuery(BaseModel):
    """Input for discovering recipes by name or dish description."""

    query: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=5, ge=1, le=10)


class RecipeDiscoveryResult(BaseModel):
    """Ordered candidates plus explicit degradation information."""

    candidates: list[RecipeCandidate] = Field(default_factory=list)
    degraded: bool = False
    message: str | None = None
