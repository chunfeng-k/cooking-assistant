from uuid import UUID

from pydantic import BaseModel

from app.models.enums import Unit


class IngredientSearchItem(BaseModel):
    """One canonical ingredient returned by a name or alias search."""

    ingredient_id: UUID
    canonical_name: str
    matched_alias: str | None = None
    category: str | None = None
    default_unit: Unit | None = None


class IngredientSearchResponse(BaseModel):
    """A stable list of ingredient matches."""

    items: list[IngredientSearchItem]
