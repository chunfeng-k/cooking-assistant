from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.models.enums import Unit

IngredientProposalName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]
IngredientProposalAlias = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]
IngredientProposalCategory = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
]


class IngredientProposalSource(BaseModel):
    """One real search result used to research a proposed new ingredient."""

    title: str | None = Field(default=None, max_length=300)
    url: str
    retrieved_at: datetime | None = None

    @field_validator("url")
    @classmethod
    def require_https_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("来源 URL 必须为 https URL")
        return value


class IngredientProposal(BaseModel):
    """A user-confirmable suggestion to add a new standard ingredient."""

    canonical_name: IngredientProposalName
    category: IngredientProposalCategory | None = None
    default_unit: Unit | None = None
    aliases: list[IngredientProposalAlias] = Field(default_factory=list, max_length=20)
    reason: str | None = Field(default=None, max_length=1000)
    confidence: float = Field(ge=0, le=1)
    verification: Literal["web_search", "llm_only"]
    sources: list[IngredientProposalSource] = Field(default_factory=list, max_length=5)


class IngredientResearchDraft(BaseModel):
    """The structured LLM output before server-owned source metadata is attached."""

    is_food_ingredient: bool
    canonical_name: IngredientProposalName | None = None
    category: IngredientProposalCategory | None = None
    default_unit: Unit | None = None
    aliases: list[IngredientProposalAlias] = Field(default_factory=list, max_length=20)
    reason: str | None = Field(default=None, max_length=1000)
    confidence: float = Field(ge=0, le=1)
