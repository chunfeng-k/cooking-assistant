from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.exceptions import ApiError


async def api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render ApiError instances using the public error envelope."""

    if not isinstance(exc, ApiError):
        raise exc

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "request_id": str(uuid4()),
            }
        },
        headers=exc.headers,
    )
