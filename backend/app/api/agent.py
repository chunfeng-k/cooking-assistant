from typing import Annotated

from fastapi import APIRouter, Depends

from app.agents import (
    AgentHistoryLimitError,
    AgentUnavailableError,
    CookingAgent,
)
from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.providers.deepseek_llm import DeepSeekLLMError, build_deepseek_llm_client
from app.schemas.agent import AgentMessageRequest, AgentResponse
from app.tools import CookingToolRegistry

router = APIRouter(prefix="/api/v1", tags=["agent"])


def get_cooking_agent(current_user: CurrentUser, session: SessionDep) -> CookingAgent:
    """Build a per-request bounded agent with the current anonymous user context."""

    settings = get_settings()
    try:
        llm = build_deepseek_llm_client(settings)
    except DeepSeekLLMError as exc:
        raise ApiError(
            code="AGENT_UNAVAILABLE",
            message="Agent 助手暂不可用",
            status_code=503,
        ) from exc
    return CookingAgent(
        llm=llm,
        tools=CookingToolRegistry(session=session, user=current_user),
        max_steps=settings.agent_max_steps,
        max_history_messages=settings.agent_max_history_messages,
    )


CookingAgentDep = Annotated[CookingAgent, Depends(get_cooking_agent)]


@router.post("/agent/messages", response_model=AgentResponse)
def send_agent_message(
    payload: AgentMessageRequest,
    _current_user: CurrentUser,
    agent: CookingAgentDep,
) -> AgentResponse:
    """Answer one client-owned conversation history without storing the dialogue."""

    try:
        return agent.handle(payload)
    except AgentHistoryLimitError as exc:
        raise ApiError(
            code="VALIDATION_ERROR",
            message=str(exc),
            status_code=422,
        ) from exc
    except AgentUnavailableError as exc:
        raise ApiError(
            code="AGENT_UNAVAILABLE",
            message="Agent 助手暂不可用",
            status_code=503,
        ) from exc
