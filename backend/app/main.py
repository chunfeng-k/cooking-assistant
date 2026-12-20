from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.agent import router as agent_router
from app.api.errors import api_error_handler
from app.api.ingredients import router as ingredients_router
from app.api.inventory import router as inventory_router
from app.api.middleware import RateLimitMiddleware
from app.api.recipes import router as recipes_router
from app.api.sessions import router as sessions_router
from app.api.shopping_lists import router as shopping_lists_router
from app.api.videos import router as videos_router
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.schemas.health import HealthResponse

settings = get_settings()

app = FastAPI(title=settings.app_name, version="0.1.0")
rate_limiter = SlidingWindowRateLimiter(
    limit=settings.rate_limit_per_minute,
    window_seconds=60,
)
app.state.rate_limiter = rate_limiter
app.add_middleware(
    RateLimitMiddleware,
    limiter=rate_limiter,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(sessions_router)
app.include_router(agent_router)
app.include_router(ingredients_router)
app.include_router(inventory_router)
app.include_router(recipes_router)
app.include_router(shopping_lists_router)
app.include_router(videos_router)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """Return service health information without requiring authentication."""

    return HealthResponse()
