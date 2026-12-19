from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import (
    IngredientRole,
    OptionalSuggestionStatus,
    ShoppingListItemStatus,
    ShoppingListReason,
    ShoppingListStatus,
    SourceType,
    Unit,
    VerificationStatus,
)


class ShoppingListCreateRequest(BaseModel):
    """Confirmed request to create one shopping list from a recipe."""

    recipe_id: UUID
    servings: int = Field(ge=1, le=20)
    client_request_id: UUID | None = None


class ShoppingListItemUpdateRequest(BaseModel):
    """The only mutable purchase state of a shopping-list item."""

    purchased: bool


class ShoppingListItemResponse(BaseModel):
    """One persisted missing required or seasoning ingredient snapshot."""

    id: UUID
    ingredient_id: UUID
    canonical_name: str
    role: IngredientRole
    required_quantity: str | None
    unit: Unit | None
    amount_text: str | None
    item_status: ShoppingListItemStatus
    reason: ShoppingListReason | None
    purchased: bool


class OptionalSuggestionResponse(BaseModel):
    """A snapshot optional ingredient suggestion stored with the list."""

    ingredient_id: UUID
    canonical_name: str
    status: OptionalSuggestionStatus


class ShoppingListSummaryResponse(BaseModel):
    """One shopping-list summary for the list endpoint."""

    id: UUID
    recipe_name: str
    status: ShoppingListStatus
    source_servings: int
    created_at: datetime
    item_count: int


class ShoppingListListResponse(BaseModel):
    """The current user's shopping-list summaries."""

    items: list[ShoppingListSummaryResponse] = Field(default_factory=list)


class ShoppingListResponse(BaseModel):
    """A complete shopping list with its item and optional-suggestion snapshots."""

    id: UUID
    recipe_id: UUID | None
    recipe_name: str
    status: ShoppingListStatus
    source_servings: int
    source_type: SourceType
    verification_status: VerificationStatus
    items: list[ShoppingListItemResponse] = Field(default_factory=list)
    optional_suggestions: list[OptionalSuggestionResponse] = Field(default_factory=list)
