from __future__ import annotations

from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.videos import get_video_search_service
from app.main import app
from app.models.enums import (
    ExtractionStatus,
    SourceType,
    VerificationStatus,
)
from app.models.recipe import Recipe
from app.providers.deepseek_search import DeepSeekSearchError, DeepSeekSearchResult
from app.providers.video import (
    BilibiliDeepSeekVideoSearchProvider,
    BilibiliSearchPageProvider,
    parse_bilibili_video_url,
)
from app.repositories import RecipeRepository
from app.schemas.video import (
    VideoResultKind,
    VideoSearchMode,
    VideoSearchResponse,
    VideoSearchResult,
)
from app.services.video_search import (
    VideoProviderUnavailableError,
    VideoSearchService,
)


class FakeSearchClient:
    def __init__(
        self,
        results: list[DeepSeekSearchResult],
        error: Exception | None = None,
    ) -> None:
        self.results = results
        self.error = error
        self.calls: list[tuple[str, int, bool]] = []

    def search(
        self,
        query: str,
        count: int,
        *,
        need_content: bool = False,
        original_question: str | None = None,
    ) -> list[DeepSeekSearchResult]:
        del original_question
        self.calls.append((query, count, need_content))
        if self.error is not None:
            raise self.error
        return self.results


class FakeVideoProvider:
    provider_id = "bilibili"

    def __init__(
        self,
        results: list[VideoSearchResult] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.results = results or []
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, limit: int) -> list[VideoSearchResult]:
        self.calls.append((query, limit))
        if self.error is not None:
            raise self.error
        return self.results


class CapturingVideoSearchService:
    def __init__(
        self,
        response: VideoSearchResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, limit: int) -> VideoSearchResponse:
        self.calls.append((query, limit))
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def _video_response() -> VideoSearchResponse:
    return VideoSearchResponse(
        mode=VideoSearchMode.PROVIDER_RESULTS,
        provider="bilibili",
        items=[
            VideoSearchResult(
                result_kind=VideoResultKind.VIDEO,
                provider="bilibili",
                external_id="BV1test",
                title="测试视频",
                url="https://www.bilibili.com/video/BV1test",
            )
        ],
    )


def _authenticate(api_client: TestClient) -> dict[str, str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_bilibili_url_parser_rejects_unsafe_or_non_video_urls() -> None:
    assert parse_bilibili_video_url(
        "https://www.bilibili.com/video/BV14NZ4YqEaz/?spm_id_from=abc#1"
    ) == ("BV14NZ4YqEaz", "https://www.bilibili.com/video/BV14NZ4YqEaz")
    assert parse_bilibili_video_url("http://www.bilibili.com/video/BV14NZ4YqEaz") is None
    assert parse_bilibili_video_url("https://evil.example/video/BV14NZ4YqEaz") is None
    assert parse_bilibili_video_url("https://www.bilibili.com/opus/123") is None


def test_bilibili_provider_filters_and_maps_real_video_links() -> None:
    results = [
        DeepSeekSearchResult(
            title="番茄炒蛋 视频",
            url="https://www.bilibili.com/video/BV14NZ4YqEaz/?spm_id_from=abc#1",
        ),
        DeepSeekSearchResult(
            title="动态",
            url="https://www.bilibili.com/opus/1095694922304978950",
        ),
        DeepSeekSearchResult(
            title="外部站",
            url="https://example.com/video/BV14NZ4YqEaz",
        ),
        DeepSeekSearchResult(
            title="重复视频",
            url="https://bilibili.com/video/BV14NZ4YqEaz/",
        ),
        DeepSeekSearchResult(
            title="第二个视频",
            url="https://m.bilibili.com/video/BV12h3F63ELa?from=search",
        ),
        DeepSeekSearchResult(
            title="非https",
            url="http://www.bilibili.com/video/BV1Gqns62EyM/",
        ),
    ]
    client = FakeSearchClient(results)
    provider = BilibiliDeepSeekVideoSearchProvider(client)  # type: ignore[arg-type]

    items = provider.search("番茄炒蛋", 5)

    assert client.calls[0] == ("site:bilibili.com 番茄炒蛋", 10, False)
    assert [item.external_id for item in items] == ["BV14NZ4YqEaz", "BV12h3F63ELa"]
    assert all(item.result_kind is VideoResultKind.VIDEO for item in items)
    assert all(item.provider == "bilibili" for item in items)
    assert all(item.thumbnail_url is None for item in items)
    assert all(item.channel_title is None for item in items)
    assert all(item.published_at is None for item in items)
    assert items[0].url == "https://www.bilibili.com/video/BV14NZ4YqEaz"

    limited = provider.search("番茄炒蛋", 1)
    assert len(limited) == 1


def test_bilibili_search_page_fallback_is_explicit() -> None:
    items = BilibiliSearchPageProvider().search("番茄 炒蛋", 5)

    assert len(items) == 1
    item = items[0]
    assert item.result_kind is VideoResultKind.SEARCH_PAGE
    assert item.provider == "bilibili"
    assert item.external_id is None
    assert item.title == "在哔哩哔哩搜索“番茄 炒蛋”"
    parsed = urlsplit(item.url)
    assert parsed.scheme == "https"
    assert parsed.hostname == "search.bilibili.com"
    assert parsed.path == "/all"
    assert parse_qs(parsed.query) == {"keyword": ["番茄 炒蛋"]}


def test_video_search_service_prefers_video_results() -> None:
    provider = FakeVideoProvider(
        results=[
            VideoSearchResult(
                result_kind=VideoResultKind.VIDEO,
                provider="bilibili",
                external_id="BV1",
                title="视频",
                url="https://www.bilibili.com/video/BV1",
            )
        ]
    )
    fallback = FakeVideoProvider(results=BilibiliSearchPageProvider().search("番茄炒蛋", 1))
    service = VideoSearchService(provider, fallback)

    response = service.search("番茄炒蛋", 5)

    assert response.mode is VideoSearchMode.PROVIDER_RESULTS
    assert response.provider == "bilibili"
    assert response.items[0].result_kind is VideoResultKind.VIDEO
    assert response.message is None
    assert fallback.calls == []


def test_video_search_service_falls_back_on_empty_or_error() -> None:
    fallback = FakeVideoProvider(results=BilibiliSearchPageProvider().search("番茄炒蛋", 1))
    empty_service = VideoSearchService(
        FakeVideoProvider(results=[]),
        fallback,
    )
    error_service = VideoSearchService(
        FakeVideoProvider(error=DeepSeekSearchError("unavailable")),
        fallback,
    )

    empty = empty_service.search("番茄炒蛋", 5)
    error = error_service.search("番茄炒蛋", 5)

    assert empty.mode is VideoSearchMode.PLATFORM_SEARCH
    assert empty.items[0].result_kind is VideoResultKind.SEARCH_PAGE
    assert empty.message == "未找到匹配的视频，已提供平台搜索入口。"
    assert error.mode is VideoSearchMode.PLATFORM_SEARCH
    assert error.message == "视频搜索暂不可用，已提供平台搜索入口。"


def test_video_search_service_raises_if_no_fallback_exists() -> None:
    service = VideoSearchService(
        FakeVideoProvider(results=[]),
        FakeVideoProvider(results=[]),
    )

    with pytest.raises(VideoProviderUnavailableError):
        service.search("番茄炒蛋", 5)


def test_video_search_api_requires_auth_and_forwards_query(
    api_client: TestClient,
) -> None:
    unauthorized = api_client.get(
        "/api/v1/videos/search",
        params={"q": "宫保鸡丁"},
    )
    assert unauthorized.status_code == 401

    fake_service = CapturingVideoSearchService(response=_video_response())
    app.dependency_overrides[get_video_search_service] = lambda: fake_service
    headers = _authenticate(api_client)
    response = api_client.get(
        "/api/v1/videos/search",
        params={"q": " 宫保鸡丁 ", "limit": 3},
        headers=headers,
    )

    assert response.status_code == 200
    assert fake_service.calls == [("宫保鸡丁", 3)]
    payload = response.json()
    assert payload["mode"] == "provider_results"
    assert payload["provider"] == "bilibili"
    assert payload["items"][0]["url"] == "https://www.bilibili.com/video/BV1test"


def test_video_search_api_uses_recipe_name_and_validates_params(
    api_client: TestClient,
    db_session: Session,
) -> None:
    recipe = RecipeRepository(db_session).add(
        Recipe(
            name="测试视频菜谱",
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            servings=2,
        )
    )
    fake_service = CapturingVideoSearchService(response=_video_response())
    app.dependency_overrides[get_video_search_service] = lambda: fake_service
    headers = _authenticate(api_client)

    by_recipe = api_client.get(
        "/api/v1/videos/search",
        params={"recipe_id": str(recipe.id), "limit": 4},
        headers=headers,
    )
    assert by_recipe.status_code == 200
    assert fake_service.calls == [("测试视频菜谱", 4)]

    missing_query = api_client.get("/api/v1/videos/search", headers=headers)
    assert missing_query.status_code == 422
    assert missing_query.json()["error"]["code"] == "VALIDATION_ERROR"

    missing_recipe = api_client.get(
        "/api/v1/videos/search",
        params={"recipe_id": str(uuid4())},
        headers=headers,
    )
    assert missing_recipe.status_code == 404
    assert missing_recipe.json()["error"]["code"] == "NOT_FOUND"

    invalid_limit = api_client.get(
        "/api/v1/videos/search",
        params={"q": "番茄炒蛋", "limit": 21},
        headers=headers,
    )
    assert invalid_limit.status_code == 422


def test_video_search_api_returns_503_when_provider_and_fallback_fail(
    api_client: TestClient,
) -> None:
    fake_service = CapturingVideoSearchService(error=VideoProviderUnavailableError("down"))
    app.dependency_overrides[get_video_search_service] = lambda: fake_service
    headers = _authenticate(api_client)

    response = api_client.get(
        "/api/v1/videos/search",
        params={"q": "宫保鸡丁"},
        headers=headers,
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "VIDEO_PROVIDER_UNAVAILABLE"
