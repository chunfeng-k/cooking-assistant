from __future__ import annotations

from app.providers.deepseek_search import DeepSeekSearchError
from app.providers.video import VideoSearchProvider
from app.schemas.video import (
    VideoSearchMode,
    VideoSearchResponse,
    VideoSearchResult,
)


class VideoProviderUnavailableError(Exception):
    """Raised when neither a concrete video provider nor a fallback is available."""


class VideoSearchService:
    """Prefer concrete video results, then fall back to a platform search page."""

    def __init__(
        self,
        primary: VideoSearchProvider,
        fallback: VideoSearchProvider,
    ) -> None:
        self._primary = primary
        self._fallback = fallback

    def search(self, query: str, limit: int) -> VideoSearchResponse:
        """Search videos and always expose whether results are concrete or a fallback."""

        failed = False
        try:
            items = self._primary.search(query, limit)
        except DeepSeekSearchError:
            items = []
            failed = True

        if items:
            return VideoSearchResponse(
                mode=VideoSearchMode.PROVIDER_RESULTS,
                provider=self._fallback.provider_id,
                items=items,
                message=None,
            )

        fallback_items = self._fallback.search(query, 1)
        if not fallback_items:
            raise VideoProviderUnavailableError("视频 Provider 不可用")
        message = (
            "视频搜索暂不可用，已提供平台搜索入口。"
            if failed
            else "未找到匹配的视频，已提供平台搜索入口。"
        )
        return self._fallback_response(fallback_items, message)

    def _fallback_response(
        self,
        items: list[VideoSearchResult],
        message: str,
    ) -> VideoSearchResponse:
        return VideoSearchResponse(
            mode=VideoSearchMode.PLATFORM_SEARCH,
            provider=self._fallback.provider_id,
            items=items,
            message=message,
        )
