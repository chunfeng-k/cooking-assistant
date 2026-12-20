from app.core.config import get_settings
from app.providers.deepseek_search import build_deepseek_search_client
from app.providers.video import (
    BilibiliDeepSeekVideoSearchProvider,
    BilibiliSearchPageProvider,
)
from app.services.video_search import VideoSearchService


def build_video_search_service() -> VideoSearchService:
    """Build the configured Bilibili video search service."""

    settings = get_settings()
    return VideoSearchService(
        primary=BilibiliDeepSeekVideoSearchProvider(build_deepseek_search_client(settings)),
        fallback=BilibiliSearchPageProvider(),
    )
