from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response returned by the health check endpoint."""

    status: Literal["ok"] = "ok"
