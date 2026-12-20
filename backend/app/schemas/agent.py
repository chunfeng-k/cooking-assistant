from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.enums import SourceType, VerificationStatus
from app.schemas.ingredient_parse import IngredientParseResult
from app.schemas.recipe_match import RecipeMatchStatus

AgentMessageText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
]
AgentReplyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=8000),
]
AgentTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class AgentIntent(StrEnum):
    """Stable internal intent names used by prompts, tests, and evals."""

    INGREDIENT_RECOMMENDATION = "ingredient_recommendation"
    TARGET_DISH = "target_dish"
    SHOPPING_LIST = "shopping_list"
    VIDEO_SEARCH = "video_search"
    CLARIFICATION = "clarification"
    OUT_OF_SCOPE = "out_of_scope"


class AgentHistoryMessage(BaseModel):
    """One client-provided conversation message; system/tool roles are rejected."""

    role: Literal["user", "assistant"]
    content: AgentMessageText


class AgentMessageRequest(BaseModel):
    """Client-owned history sent with one agent request."""

    messages: list[AgentHistoryMessage] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def require_last_user_message(self) -> Self:
        if self.messages[-1].role != "user":
            raise ValueError("最后一条消息必须来自用户")
        return self


class AgentSource(BaseModel):
    """A real source returned by a tool; URLs must not be invented by the LLM."""

    source_type: str = Field(min_length=1, max_length=32)
    title: AgentTitle | None = None
    url: str | None = None
    retrieved_at: datetime | None = None
    warning: str | None = Field(default=None, max_length=500)
    verification_status: VerificationStatus | None = None

    @field_validator("url")
    @classmethod
    def require_https_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("来源 URL 必须为 https URL")
        return value


class AgentRecipeCandidate(BaseModel):
    """Reduced recipe candidate summary accepted in a UI action."""

    id: UUID | None = None
    name: AgentTitle
    source_type: SourceType
    verification_status: VerificationStatus
    warning: str | None = Field(default=None, max_length=500)


class ShowRecipeCandidatesPayload(BaseModel):
    """Candidates for the frontend to show; no write is performed."""

    candidates: list[AgentRecipeCandidate] = Field(min_length=1, max_length=10)


class ShowRecipeMatchPayload(BaseModel):
    """A suggestion to open a recipe's detail and match view."""

    recipe_id: UUID
    name: AgentTitle | None = None
    match_status: RecipeMatchStatus | None = None
    explanation: str | None = Field(default=None, max_length=2000)


class ProposeShoppingListPayload(BaseModel):
    """A preview suggestion; the frontend must confirm recipe and servings."""

    recipe_id: UUID
    servings: int = Field(ge=1, le=20)
    recipe_name: AgentTitle | None = None


class ShowVideoSearchPayload(BaseModel):
    """A video-search entry suggestion, not a search performed by the agent."""

    q: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
        | None
    ) = None
    recipe_id: UUID | None = None

    @model_validator(mode="after")
    def require_query_or_recipe(self) -> Self:
        if self.q is None and self.recipe_id is None:
            raise ValueError("q 或 recipe_id 至少提供一个")
        return self


class ProposeInventorySaveAction(BaseModel):
    """A parsed inventory result awaiting user confirmation."""

    type: Literal["propose_inventory_save"] = "propose_inventory_save"
    payload: IngredientParseResult


class ShowRecipeCandidatesAction(BaseModel):
    """Show discovered recipe candidates to the user."""

    type: Literal["show_recipe_candidates"] = "show_recipe_candidates"
    payload: ShowRecipeCandidatesPayload


class ShowRecipeMatchAction(BaseModel):
    """Open a recipe's current-inventory match view."""

    type: Literal["show_recipe_match"] = "show_recipe_match"
    payload: ShowRecipeMatchPayload


class ProposeShoppingListAction(BaseModel):
    """Suggest a shopping list that the user must confirm."""

    type: Literal["propose_shopping_list"] = "propose_shopping_list"
    payload: ProposeShoppingListPayload


class ShowVideoSearchAction(BaseModel):
    """Suggest a Bilibili video search entry."""

    type: Literal["show_video_search"] = "show_video_search"
    payload: ShowVideoSearchPayload


AgentAction = Annotated[
    ProposeInventorySaveAction
    | ShowRecipeCandidatesAction
    | ShowRecipeMatchAction
    | ProposeShoppingListAction
    | ShowVideoSearchAction,
    Field(discriminator="type"),
]


class AgentFinalAnswer(BaseModel):
    """The only structured fields the LLM may return in its final-answer tool."""

    reply: AgentReplyText
    actions: list[AgentAction] = Field(default_factory=list, max_length=10)


class AgentResponse(AgentFinalAnswer):
    """Public agent response; sources and degradation are added by the server."""

    sources: list[AgentSource] = Field(default_factory=list, max_length=20)
    degraded: bool = False
