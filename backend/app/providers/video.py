from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import urlencode, urlsplit

from app.providers.deepseek_search import DeepSeekSearchClient
from app.schemas.video import VideoResultKind, VideoSearchResult

_BILIBILI_VIDEO_HOSTS = frozenset({"www.bilibili.com", "bilibili.com", "m.bilibili.com"})
_BILIBILI_VIDEO_PATH = re.compile(r"^/video/(?P<external_id>BV[0-9A-Za-z]+|av\d+)/?$")
_BILIBILI_SEARCH_URL = "https://search.bilibili.com/all"


class VideoSearchProvider(Protocol):
    """Interface for concrete-video or platform-search providers."""

    provider_id: str

    def search(self, query: str, limit: int) -> list[VideoSearchResult]:
        """Return up to limit video or search-page items."""


def parse_bilibili_video_url(url: str) -> tuple[str, str] | None:
    """Validate a Bilibili video URL and return its id and canonical URL."""

    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https":
        return None
    hostname = parsed.hostname
    if hostname is None or hostname.lower() not in _BILIBILI_VIDEO_HOSTS:
        return None
    match = _BILIBILI_VIDEO_PATH.match(parsed.path)
    if match is None:
        return None
    external_id = match.group("external_id")
    return external_id, f"https://www.bilibili.com/video/{external_id}"


class BilibiliDeepSeekVideoSearchProvider:
    """Discover real Bilibili video links through DeepSeek Search results."""

    provider_id = "bilibili"

    def __init__(self, client: DeepSeekSearchClient) -> None:
        self._client = client

    def search(self, query: str, limit: int) -> list[VideoSearchResult]:
        if limit < 1:
            return []
        search_count = min(50, max(limit * 2, 10))
        results = self._client.search(
            f"site:bilibili.com {query}",
            search_count,
            need_content=False,
        )
        items: list[VideoSearchResult] = []
        seen_ids: set[str] = set()
        for result in results:
            parsed = parse_bilibili_video_url(result.url)
            if parsed is None:
                continue
            external_id, canonical_url = parsed
            if external_id in seen_ids:
                continue
            seen_ids.add(external_id)
            items.append(
                VideoSearchResult(
                    result_kind=VideoResultKind.VIDEO,
                    provider=self.provider_id,
                    external_id=external_id,
                    title=result.title.strip() or result.url,
                    url=canonical_url,
                    thumbnail_url=None,
                    channel_title=None,
                    published_at=None,
                )
            )
            if len(items) >= limit:
                break
        return items


class BilibiliSearchPageProvider:
    """Build the explicitly labeled Bilibili official search-page fallback."""

    provider_id = "bilibili"

    def search(self, query: str, limit: int) -> list[VideoSearchResult]:
        del limit
        search_url = f"{_BILIBILI_SEARCH_URL}?{urlencode({'keyword': query})}"
        return [
            VideoSearchResult(
                result_kind=VideoResultKind.SEARCH_PAGE,
                provider=self.provider_id,
                external_id=None,
                title=f"在哔哩哔哩搜索“{query}”",
                url=search_url,
                thumbnail_url=None,
                channel_title=None,
                published_at=None,
            )
        ]
