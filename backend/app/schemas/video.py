from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class VideoResultKind(StrEnum):
    """Whether a result is a concrete video or a platform search page."""

    VIDEO = "video"
    SEARCH_PAGE = "search_page"


class VideoSearchMode(StrEnum):
    """How the video search response was fulfilled."""

    PROVIDER_RESULTS = "provider_results"
    PLATFORM_SEARCH = "platform_search"


class VideoSearchResult(BaseModel):
    """One video or platform-search item returned by a video provider."""

    result_kind: VideoResultKind
    provider: str
    external_id: str | None = None
    title: str
    url: str
    thumbnail_url: str | None = None
    channel_title: str | None = None
    published_at: datetime | None = None


class VideoSearchResponse(BaseModel):
    """A provider result list or an explicit platform-search fallback."""

    mode: VideoSearchMode
    provider: str
    items: list[VideoSearchResult]
    message: str | None = None
