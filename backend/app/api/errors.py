from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.exceptions import ApiError


def error_payload(
    *,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    """Build the public error response envelope."""

    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": str(uuid4()),
        }
    }


async def api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render ApiError instances using the public error envelope."""

    if not isinstance(exc, ApiError):
        raise exc

    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(
            code=exc.code,
            message=exc.message,
            details=exc.details,
        ),
        headers=exc.headers,
    )
