from typing import Literal

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    """One structured-output or chat message sent to an LLM provider."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class LLMToolCall(BaseModel):
    """One function tool call returned by an LLM."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: str


class LLMToolCallMessage(BaseModel):
    """An assistant message that may contain function tool calls."""

    role: Literal["assistant"] = "assistant"
    content: str | None = None
    tool_calls: list[LLMToolCall] = Field(min_length=1)


class LLMToolResultMessage(BaseModel):
    """A server-generated tool result message."""

    role: Literal["tool"] = "tool"
    tool_call_id: str = Field(min_length=1)
    content: str = Field(min_length=1)


LLMProviderMessage = LLMMessage | LLMToolCallMessage | LLMToolResultMessage


class LLMToolDefinition(BaseModel):
    """A function tool definition in the provider-neutral adapter schema."""

    name: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)
    parameters: dict[str, object]


class LLMToolCompletion(BaseModel):
    """One LLM completion that may request tools or return final text."""

    content: str | None = None
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
