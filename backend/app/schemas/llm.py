from typing import Literal

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    """One message sent to a structured-output LLM provider."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)
