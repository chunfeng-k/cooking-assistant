from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import SourceType, VerificationStatus
from app.models.user import User
from app.providers.ingredient_parse_llm import build_ingredient_parse_fallback
from app.schemas.agent import AgentSource
from app.schemas.inventory import format_quantity
from app.schemas.llm import LLMToolDefinition
from app.schemas.recipe import RecipeDetailResponse
from app.schemas.recipe_discovery import RecipeCandidate, RecipeDiscoveryQuery
from app.schemas.recipe_match import RecipeMatchPreferences, RecipeRecommendationRequest
from app.schemas.video import VideoResultKind, VideoSearchResponse
from app.services.ingredient_parsing import IngredientParseService
from app.services.inventory import InventoryService
from app.services.recipe_detail import RecipeDetailService
from app.services.recipe_discovery import RecipeDiscoveryService
from app.services.recipe_discovery_runtime import build_recipe_discovery_service
from app.services.recipe_matching import RecipeMatchingService
from app.services.video_search import VideoProviderUnavailableError, VideoSearchService
from app.services.video_search_runtime import build_video_search_service
from app.tools.base import CookingToolError, ToolExecutionResult


class _ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParseIngredientsArgs(_ToolArgs):
    text: str = Field(min_length=1, max_length=2000, description="用户输入的食材文本")


class GetInventoryArgs(_ToolArgs):
    pass


class DiscoverRecipesArgs(_ToolArgs):
    query: str = Field(min_length=1, max_length=100, description="菜名或菜品描述")
    limit: int = Field(default=5, ge=1, le=10, description="最多返回多少道候选菜谱")


class RecommendRecipesArgs(_ToolArgs):
    limit: int = Field(default=5, ge=1, le=20, description="最多返回多少道推荐菜谱")
    max_cooking_time_minutes: int | None = Field(
        default=None,
        ge=1,
        description="可选的最长烹饪时间",
    )


class RecipeIdArgs(_ToolArgs):
    recipe_id: UUID = Field(description="菜谱 ID")


class SearchVideosArgs(_ToolArgs):
    query: str = Field(min_length=1, max_length=100, description="视频搜索关键词")
    limit: int = Field(default=5, ge=1, le=20, description="最多返回多少条视频结果")


@dataclass(frozen=True, slots=True)
class _RegisteredTool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[BaseModel], ToolExecutionResult]


class CookingToolRegistry:
    """Read-only tool adapters over existing application services."""

    def __init__(
        self,
        *,
        session: Session,
        user: User,
        discovery_service: RecipeDiscoveryService | None = None,
        video_service: VideoSearchService | None = None,
    ) -> None:
        self._session = session
        self._user = user
        self._discovery_service = discovery_service
        self._video_service = video_service
        self._tools = {tool.name: tool for tool in self._registered_tools()}

    def tool_definitions(self) -> list[LLMToolDefinition]:
        """Return provider-neutral function definitions for the whitelisted tools."""

        return [
            LLMToolDefinition(
                name=tool.name,
                description=tool.description,
                parameters=tool.args_model.model_json_schema(),
            )
            for tool in self._tools.values()
        ]

    def execute(self, name: str, arguments: str) -> ToolExecutionResult:
        """Validate one LLM tool call and execute its whitelisted adapter."""

        tool = self._tools.get(name)
        if tool is None:
            raise CookingToolError("工具不在白名单内", code="TOOL_NOT_ALLOWED")
        try:
            parsed = json.loads(arguments.strip() or "{}")
        except (TypeError, json.JSONDecodeError) as exc:
            raise CookingToolError("工具参数不是有效 JSON", code="TOOL_ARGUMENT_ERROR") from exc
        if not isinstance(parsed, dict):
            raise CookingToolError("工具参数必须是 JSON 对象", code="TOOL_ARGUMENT_ERROR")
        try:
            args = tool.args_model.model_validate(parsed)
        except ValidationError as exc:
            raise CookingToolError("工具参数不符合 Schema", code="TOOL_ARGUMENT_ERROR") from exc
        try:
            return tool.handler(args)
        except CookingToolError:
            raise
        except Exception as exc:
            raise CookingToolError("工具执行失败", code="TOOL_EXECUTION_ERROR") from exc

    def _registered_tools(self) -> list[_RegisteredTool]:
        return [
            _RegisteredTool(
                "parse_ingredients",
                "把自然语言食材文本解析为标准食材候选和数量；只解析，不保存库存。",
                ParseIngredientsArgs,
                self._handle_parse_ingredients,
            ),
            _RegisteredTool(
                "get_inventory",
                "读取当前匿名用户已确认的库存。",
                GetInventoryArgs,
                self._handle_get_inventory,
            ),
            _RegisteredTool(
                "discover_recipes",
                "按菜名或描述发现菜谱候选，返回来源、审核状态和待确认配料；不修改用户数据。",
                DiscoverRecipesArgs,
                self._handle_discover_recipes,
            ),
            _RegisteredTool(
                "recommend_recipes",
                "根据当前库存推荐已验证的标准菜谱，并返回匹配摘要。",
                RecommendRecipesArgs,
                self._handle_recommend_recipes,
            ),
            _RegisteredTool(
                "get_recipe_details",
                "读取指定菜谱详情、配料、来源和审核信息。",
                RecipeIdArgs,
                self._handle_recipe_detail,
            ),
            _RegisteredTool(
                "calculate_missing_ingredients",
                "计算指定菜谱与当前库存的匹配状态、缺失食材和需确认项。",
                RecipeIdArgs,
                self._handle_calculate_missing,
            ),
            _RegisteredTool(
                "search_cooking_videos",
                "仅在用户确认想看某道菜的视频教程后，按菜名搜索 Bilibili 教学视频；"
                "结果和平台搜索页链接都来自 Provider。",
                SearchVideosArgs,
                self._handle_search_videos,
            ),
        ]

    def _handle_parse_ingredients(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(ParseIngredientsArgs, raw)
        result = IngredientParseService(
            self._session,
            fallback=build_ingredient_parse_fallback(get_settings()),
        ).parse(args.text)
        return ToolExecutionResult(content=result.model_dump(mode="json"))

    def _handle_get_inventory(self, raw: BaseModel) -> ToolExecutionResult:
        del raw
        items = InventoryService(self._session).list_items(self._user)
        return ToolExecutionResult(
            content={
                "items": [
                    {
                        "ingredient_id": str(item.ingredient_id),
                        "canonical_name": item.ingredient.canonical_name,
                        "quantity": format_quantity(item.quantity),
                        "unit": item.unit.value if item.unit is not None else None,
                        "quantity_status": item.quantity_status.value,
                        "expiry_date": (
                            item.expiry_date.isoformat() if item.expiry_date is not None else None
                        ),
                    }
                    for item in items
                ]
            }
        )

    def _handle_discover_recipes(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(DiscoverRecipesArgs, raw)
        service = self._discovery_service or build_recipe_discovery_service(self._session)
        self._discovery_service = service
        result = service.discover(RecipeDiscoveryQuery(query=args.query, limit=args.limit))
        self._session.commit()
        return ToolExecutionResult(
            content=result.model_dump(mode="json"),
            sources=tuple(_candidate_source(candidate) for candidate in result.candidates),
            degraded=result.degraded,
            untrusted=True,
        )

    def _handle_recommend_recipes(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(RecommendRecipesArgs, raw)
        preferences = (
            RecipeMatchPreferences(max_cooking_time_minutes=args.max_cooking_time_minutes)
            if args.max_cooking_time_minutes is not None
            else None
        )
        request = RecipeRecommendationRequest(limit=args.limit, preferences=preferences)
        response = RecipeMatchingService(self._session).recommend(self._user, request)
        return ToolExecutionResult(
            content=response.model_dump(mode="json"),
            sources=tuple(
                _summary_source(
                    summary.source_type,
                    summary.name,
                    summary.verification_status,
                )
                for summary in response.items
            ),
        )

    def _handle_recipe_detail(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(RecipeIdArgs, raw)
        detail = RecipeDetailService(self._session).get(args.recipe_id)
        if detail is None:
            raise CookingToolError("菜谱不存在", code="NOT_FOUND")
        source = _detail_source(detail)
        return ToolExecutionResult(
            content=detail.model_dump(mode="json"),
            sources=(source,),
            untrusted=detail.source_type is not SourceType.CURATED,
        )

    def _handle_calculate_missing(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(RecipeIdArgs, raw)
        summary = RecipeMatchingService(self._session).match(self._user, args.recipe_id)
        if summary is None:
            raise CookingToolError("菜谱不存在", code="NOT_FOUND")
        return ToolExecutionResult(
            content=summary.model_dump(mode="json"),
            sources=(
                _summary_source(
                    summary.source_type,
                    summary.name,
                    summary.verification_status,
                ),
            ),
            untrusted=summary.source_type is not SourceType.CURATED,
        )

    def _handle_search_videos(self, raw: BaseModel) -> ToolExecutionResult:
        args = cast(SearchVideosArgs, raw)
        service = self._video_service or build_video_search_service()
        self._video_service = service
        try:
            response = service.search(args.query, args.limit)
        except VideoProviderUnavailableError as exc:
            raise CookingToolError("视频搜索暂不可用", code="VIDEO_UNAVAILABLE") from exc
        return ToolExecutionResult(
            content=response.model_dump(mode="json"),
            sources=tuple(_video_source(response, index) for index in range(len(response.items))),
            untrusted=True,
        )


def _clip(value: str | None, max_length: int) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    return normalized[:max_length]


def _warning_for_status(status: VerificationStatus) -> str | None:
    if status is VerificationStatus.DRAFT:
        return "尚未人工审核"
    if status is VerificationStatus.REVIEWED:
        return "已人工审核，尚未验证"
    return None


def _summary_source(
    source_type: SourceType,
    name: str,
    verification_status: VerificationStatus,
) -> AgentSource:
    return AgentSource(
        source_type=source_type.value,
        title=_clip(name, 200),
        verification_status=verification_status,
        warning=_warning_for_status(verification_status),
    )


def _candidate_source(candidate: RecipeCandidate) -> AgentSource:
    return AgentSource(
        source_type=candidate.source_type.value,
        title=_clip(candidate.source.title or candidate.name, 200),
        url=candidate.source.url,
        retrieved_at=candidate.source.retrieved_at,
        warning=_clip(candidate.warning, 500),
        verification_status=candidate.verification_status,
    )


def _detail_source(detail: RecipeDetailResponse) -> AgentSource:
    title = _clip(detail.source.title or detail.name, 200)
    return AgentSource(
        source_type=detail.source_type.value,
        title=title,
        url=detail.source.url,
        retrieved_at=detail.source.retrieved_at,
        warning=_warning_for_status(detail.verification_status),
        verification_status=detail.verification_status,
    )


def _video_source(response: VideoSearchResponse, index: int) -> AgentSource:
    item = response.items[index]
    is_video = item.result_kind is VideoResultKind.VIDEO
    return AgentSource(
        source_type="bilibili" if is_video else "bilibili_search_page",
        title=_clip(item.title, 200),
        url=item.url,
        warning=None if is_video else "平台搜索页，不是具体视频",
        verification_status=None,
    )
