from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from app.providers.deepseek_search import (
    DeepSeekSearchClient,
    DeepSeekSearchError,
)


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    api_key: str = "test-search-key",
    max_attempts: int = 2,
) -> DeepSeekSearchClient:
    return DeepSeekSearchClient(
        base_url="https://api.deepseek.com/v1/tools",
        api_key=api_key,
        connect_timeout_seconds=1,
        read_timeout_seconds=1,
        max_attempts=max_attempts,
        backoff_seconds=0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
    )


def test_deepseek_search_sends_request_and_parses_results() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["auth"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "番茄炒蛋做法",
                        "url": "https://example.com/recipe",
                        "snippet": "简短摘要",
                        "summary": "较长摘要",
                        "date": "2026-12-18T00:00:00Z",
                    }
                ]
            },
        )

    results = _client(handler).search(
        "番茄炒蛋",
        3,
        need_content=False,
        original_question="番茄炒蛋怎么做",
    )

    assert captured["path"] == "/v1/tools/search"
    assert captured["auth"] == "Bearer test-search-key"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["query"] == "番茄炒蛋"
    assert body["count"] == 3
    assert body["need_content"] is False
    assert body["ori_question"] == "番茄炒蛋怎么做"
    assert len(results) == 1
    assert results[0].title == "番茄炒蛋做法"
    assert results[0].url == "https://example.com/recipe"
    assert results[0].summary == "较长摘要"


def test_deepseek_search_retries_transient_status() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"results": []})

    results = _client(handler, max_attempts=2).search("番茄炒蛋", 1)

    assert call_count == 2
    assert results == []


def test_deepseek_search_retries_read_timeouts() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.ReadTimeout("slow response", request=request)
        return httpx.Response(200, json={"results": []})

    results = _client(handler, max_attempts=2).search("番茄炒蛋", 1)

    assert call_count == 2
    assert results == []


def test_deepseek_search_fails_after_timeout_retries() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("slow response", request=request)

    with pytest.raises(DeepSeekSearchError, match="超时"):
        _client(handler, max_attempts=2).search("番茄炒蛋", 1)

    assert call_count == 2


def test_deepseek_search_requires_api_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("request must not be sent without a key")

    with pytest.raises(DeepSeekSearchError):
        _client(handler, api_key="").search("番茄炒蛋", 1)


def test_deepseek_search_rejects_invalid_responses() -> None:
    def invalid_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    def invalid_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": "not-a-list"})

    with pytest.raises(DeepSeekSearchError):
        _client(invalid_json).search("番茄炒蛋", 1)
    with pytest.raises(DeepSeekSearchError):
        _client(invalid_shape).search("番茄炒蛋", 1)


def test_deepseek_search_does_not_retry_auth_errors() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(401)

    with pytest.raises(DeepSeekSearchError, match="鉴权失败"):
        _client(handler, max_attempts=2).search("番茄炒蛋", 1)

    assert call_count == 1
