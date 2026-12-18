from typing import Literal

from pydantic import BaseModel


class SessionResponse(BaseModel):
    """Response returned when a new anonymous session is issued."""

    token: str
    token_type: Literal["Bearer"] = "Bearer"
    idle_timeout_days: int
