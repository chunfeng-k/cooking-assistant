from __future__ import annotations

from dataclasses import dataclass

from app.schemas.agent import AgentSource


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    """JSON-safe content returned to the LLM plus server-owned source metadata."""

    content: dict[str, object]
    sources: tuple[AgentSource, ...] = ()
    degraded: bool = False
    untrusted: bool = False


class CookingToolError(Exception):
    """Raised when a tool call is not whitelisted or cannot be completed."""

    def __init__(self, message: str, *, code: str = "TOOL_ERROR") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
