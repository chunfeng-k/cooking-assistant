from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.providers.deepseek_search import build_deepseek_search_client
from app.providers.video import (
    BilibiliDeepSeekVideoSearchProvider,
    BilibiliSearchPageProvider,
)
from app.repositories import RecipeRepository
from app.schemas.video import VideoSearchResponse
from app.services.video_search import (
    VideoProviderUnavailableError,
    VideoSearchService,
)

router = APIRouter(prefix="/api/v1", tags=["videos"])


def get_video_search_service() -> VideoSearchService:
    """Build the configured Bilibili video search service."""

    settings = get_settings()
    return VideoSearchService(
        primary=BilibiliDeepSeekVideoSearchProvider(build_deepseek_search_client(settings)),
        fallback=BilibiliSearchPageProvider(),
    )


VideoSearchServiceDep = Annotated[VideoSearchService, Depends(get_video_search_service)]


@router.get("/videos/search", response_model=VideoSearchResponse)
def search_videos(
    _current_user: CurrentUser,
    session: SessionDep,
    service: VideoSearchServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    recipe_id: UUID | None = None,
) -> VideoSearchResponse:
    """Search Bilibili videos, with a clearly labeled platform-search fallback."""

    query = q.strip() if q is not None else ""
    if not query:
        if recipe_id is None:
            raise ApiError(
                code="VALIDATION_ERROR",
                message="q 或 recipe_id 至少提供一个",
                status_code=422,
            )
        recipe = RecipeRepository(session).get(recipe_id)
        if recipe is None:
            raise ApiError(
                code="NOT_FOUND",
                message="菜谱不存在",
                status_code=404,
            )
        query = recipe.name

    try:
        return service.search(query, limit)
    except VideoProviderUnavailableError as exc:
        raise ApiError(
            code="VIDEO_PROVIDER_UNAVAILABLE",
            message="视频搜索暂不可用",
            status_code=503,
        ) from exc
