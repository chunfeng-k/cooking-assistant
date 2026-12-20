from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import ValidationError

from app.agents.prompt import AGENT_SYSTEM_PROMPT
from app.core.untrusted import wrap_untrusted_content
from app.models.enums import SourceType, VerificationStatus
from app.providers.deepseek_llm import DeepSeekLLMClient, DeepSeekLLMError
from app.schemas.agent import (
    AgentAction,
    AgentFinalAnswer,
    AgentMessageRequest,
    AgentResponse,
    AgentSource,
    ShowRecipeCandidatesAction,
    ShowVideoSearchAction,
    ShowVideoSearchPayload,
)
from app.schemas.llm import (
    LLMMessage,
    LLMProviderMessage,
    LLMToolCallMessage,
    LLMToolDefinition,
    LLMToolResultMessage,
)
from app.tools import CookingToolError, CookingToolRegistry, ToolExecutionResult

FINAL_ANSWER_TOOL_NAME = "final_answer"
MAX_AGENT_ACTIONS = 10


@dataclass(frozen=True, slots=True)
class _RecommendedRecipe:
    recipe_id: UUID
    name: str


class AgentUnavailableError(Exception):
    """Raised when the configured LLM cannot complete any agent step."""


class AgentHistoryLimitError(ValueError):
    """Raised when configured history limits reject the client-owned history."""


class CookingAgent:
    """Thin single-agent loop over native tool calls and read-only tools."""

    def __init__(
        self,
        *,
        llm: DeepSeekLLMClient,
        tools: CookingToolRegistry,
        max_steps: int = 6,
        max_history_messages: int = 20,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        if max_history_messages < 1:
            raise ValueError("max_history_messages must be at least 1")
        self._llm = llm
        self._tools = tools
        self._max_steps = max_steps
        self._max_history_messages = max_history_messages

    def handle(self, request: AgentMessageRequest) -> AgentResponse:
        """Run the bounded loop and return a schema-validated public response."""

        if len(request.messages) > self._max_history_messages:
            raise AgentHistoryLimitError(f"消息历史最多允许 {self._max_history_messages} 条")

        messages: list[LLMProviderMessage] = [
            LLMMessage(role="system", content=AGENT_SYSTEM_PROMPT),
        ]
        messages.extend(
            LLMMessage(role=message.role, content=message.content) for message in request.messages
        )
        tool_definitions = [*self._tools.tool_definitions(), _final_answer_definition()]
        sources: list[AgentSource] = []
        degraded = False
        recommended_recipes: list[_RecommendedRecipe] = []

        for _ in range(self._max_steps):
            try:
                completion = self._llm.chat_with_tools(
                    messages=messages,
                    tools=tool_definitions,
                )
            except DeepSeekLLMError as exc:
                raise AgentUnavailableError("Agent 助手暂不可用") from exc

            if completion.tool_calls:
                messages.append(
                    LLMToolCallMessage(
                        content=completion.content,
                        tool_calls=completion.tool_calls,
                    )
                )
                data_calls = [
                    call for call in completion.tool_calls if call.name != FINAL_ANSWER_TOOL_NAME
                ]
                final_calls = [
                    call for call in completion.tool_calls if call.name == FINAL_ANSWER_TOOL_NAME
                ]
                for call in data_calls:
                    try:
                        result = self._tools.execute(call.name, call.arguments)
                    except CookingToolError as exc:
                        degraded = True
                        messages.append(
                            LLMToolResultMessage(
                                tool_call_id=call.id,
                                content=_tool_error_content(exc),
                            )
                        )
                        continue
                    degraded = degraded or result.degraded
                    if call.name == "recommend_recipes":
                        recommended_recipes = _extract_recommended_recipes(result)
                    sources = _merge_sources(sources, result.sources)
                    messages.append(
                        LLMToolResultMessage(
                            tool_call_id=call.id,
                            content=_tool_result_content(result),
                        )
                    )

                if final_calls:
                    if data_calls:
                        degraded = True
                        for call in final_calls:
                            messages.append(
                                LLMToolResultMessage(
                                    tool_call_id=call.id,
                                    content=_tool_error_content(
                                        CookingToolError(
                                            "请先等待数据工具结果，再单独调用 final_answer",
                                            code="FINAL_ANSWER_TOO_EARLY",
                                        )
                                    ),
                                )
                            )
                        continue
                    final_answer = _parse_final_answer(final_calls[0].arguments)
                    if final_answer is not None:
                        return AgentResponse(
                            reply=final_answer.reply,
                            actions=_with_recommended_video_actions(
                                _sanitize_actions(final_answer.actions),
                                recommended_recipes,
                            ),
                            sources=_limit_sources(sources),
                            degraded=degraded,
                        )
                    degraded = True
                    messages.append(
                        LLMToolResultMessage(
                            tool_call_id=final_calls[0].id,
                            content=_tool_error_content(
                                CookingToolError(
                                    "最终答复参数不符合 Schema",
                                    code="INVALID_FINAL_ANSWER",
                                )
                            ),
                        )
                    )
                    for extra_call in final_calls[1:]:
                        messages.append(
                            LLMToolResultMessage(
                                tool_call_id=extra_call.id,
                                content=_tool_error_content(
                                    CookingToolError(
                                        "只允许一次 final_answer 调用",
                                        code="INVALID_FINAL_ANSWER",
                                    )
                                ),
                            )
                        )
                continue

            if completion.content:
                return AgentResponse(
                    reply=completion.content[:8000],
                    actions=_with_recommended_video_actions([], recommended_recipes),
                    sources=_limit_sources(sources),
                    degraded=degraded,
                )

        return AgentResponse(
            reply=(
                "我暂时无法在限定步骤内完成这个请求。请缩小问题范围，"
                "或明确告诉我一道菜、食材或需要的操作。"
            ),
            actions=[],
            sources=_limit_sources(sources),
            degraded=True,
        )


def _final_answer_definition() -> LLMToolDefinition:
    return LLMToolDefinition(
        name=FINAL_ANSWER_TOOL_NAME,
        description=(
            "提交最终答复。先完成所需的数据工具调用，再单独调用本工具。"
            "reply 是中文答复；actions 是仅供前端展示和用户确认的 UI 建议，不是已执行操作。"
        ),
        parameters=AgentFinalAnswer.model_json_schema(),
    )


def _parse_final_answer(arguments: str) -> AgentFinalAnswer | None:
    try:
        return AgentFinalAnswer.model_validate_json(arguments)
    except (ValidationError, ValueError):
        return None


def _tool_result_content(result: ToolExecutionResult) -> str:
    content = json.dumps(result.content, ensure_ascii=False, separators=(",", ":"))
    if result.untrusted:
        return wrap_untrusted_content(content, source="untrusted tool result")
    return content


def _tool_error_content(error: CookingToolError) -> str:
    return json.dumps(
        {"error": {"code": error.code, "message": error.message}},
        ensure_ascii=False,
    )


def _merge_sources(
    current: list[AgentSource],
    additions: tuple[AgentSource, ...],
) -> list[AgentSource]:
    merged = list(current)
    seen = {
        (
            source.source_type,
            source.title,
            source.url,
            source.retrieved_at,
            source.warning,
            source.verification_status,
        )
        for source in merged
    }
    for source in additions:
        key: tuple[
            str,
            str | None,
            str | None,
            datetime | None,
            str | None,
            VerificationStatus | None,
        ] = (
            source.source_type,
            source.title,
            source.url,
            source.retrieved_at,
            source.warning,
            source.verification_status,
        )
        if key not in seen:
            merged.append(source)
            seen.add(key)
    return merged


def _limit_sources(sources: list[AgentSource]) -> list[AgentSource]:
    return sources[:20]


def _extract_recommended_recipes(result: ToolExecutionResult) -> list[_RecommendedRecipe]:
    """Read recipe references from a successful read-only recommendation result."""

    if not isinstance(result.content, dict):
        return []
    raw_items = result.content.get("items")
    if not isinstance(raw_items, list):
        return []
    recipes: list[_RecommendedRecipe] = []
    seen: set[UUID] = set()
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            continue
        raw_id = raw_item.get("id")
        name = raw_item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            recipe_id = UUID(str(raw_id))
        except (TypeError, ValueError, AttributeError):
            continue
        if recipe_id in seen:
            continue
        seen.add(recipe_id)
        recipes.append(_RecommendedRecipe(recipe_id=recipe_id, name=name.strip()))
    return recipes


def _with_recommended_video_actions(
    actions: list[AgentAction],
    recommended_recipes: list[_RecommendedRecipe],
) -> list[AgentAction]:
    """Guarantee one video tutorial entry per server-confirmed recommendation."""

    if not recommended_recipes:
        return actions
    recommended_ids = {reference.recipe_id for reference in recommended_recipes}
    recommended_names = {reference.name for reference in recommended_recipes}
    remaining: list[AgentAction] = []
    for action in actions:
        if isinstance(action, ShowVideoSearchAction):
            query = action.payload.q or ""
            if action.payload.recipe_id in recommended_ids or any(
                name in query for name in recommended_names
            ):
                continue
        remaining.append(action)

    generated = [
        ShowVideoSearchAction(
            payload=ShowVideoSearchPayload(
                q=reference.name,
                recipe_id=reference.recipe_id,
            )
        )
        for reference in recommended_recipes
    ]
    available = max(0, MAX_AGENT_ACTIONS - len(remaining))
    return [*remaining, *generated[:available]]


def _sanitize_actions(actions: list[AgentAction]) -> list[AgentAction]:
    sanitized: list[AgentAction] = []
    for action in actions:
        if isinstance(action, ShowRecipeCandidatesAction):
            candidates = []
            for candidate in action.payload.candidates:
                if (
                    candidate.source_type is not SourceType.CURATED
                    and candidate.verification_status is VerificationStatus.VERIFIED
                ):
                    candidate = candidate.model_copy(
                        update={
                            "verification_status": VerificationStatus.DRAFT,
                            "warning": candidate.warning or "外部候选需人工审核",
                        }
                    )
                candidates.append(candidate)
            action = action.model_copy(
                update={"payload": action.payload.model_copy(update={"candidates": candidates})}
            )
        sanitized.append(action)
    return sanitized
