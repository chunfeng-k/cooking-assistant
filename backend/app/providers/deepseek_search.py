from __future__ import annotations

import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings

_RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}


class DeepSeekSearchError(Exception):
    """Raised when the DeepSeek Search API request fails or returns invalid data."""


class DeepSeekSearchResult(BaseModel):
    """A validated result returned by the DeepSeek Search API."""

    title: str
    url: str = Field(min_length=1)
    snippet: str = ""
    summary: str | None = None
    date: str | None = None
    content: str = ""


class DeepSeekSearchClient:
    """Synchronous client for the DeepSeek Search API."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        connect_timeout_seconds: float,
        read_timeout_seconds: float,
        max_attempts: int,
        backoff_seconds: float,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._connect_timeout_seconds = connect_timeout_seconds
        self._read_timeout_seconds = read_timeout_seconds
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._transport = transport
        self._sleep = sleep

    def search(
        self,
        query: str,
        count: int,
        *,
        need_content: bool = False,
        original_question: str | None = None,
    ) -> list[DeepSeekSearchResult]:
        """Search the web through the DeepSeek Search API."""

        normalized_query = query.strip()
        if not normalized_query:
            raise DeepSeekSearchError("搜索词不能为空")
        if not 1 <= count <= 50:
            raise DeepSeekSearchError("搜索条数必须在 1 到 50 之间")
        api_key = self._api_key.strip() if self._api_key else ""
        if not api_key:
            raise DeepSeekSearchError("未配置 DeepSeek Search API Key")
        parsed = urlsplit(self._base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise DeepSeekSearchError("DeepSeek Search 服务地址必须为 https URL")

        payload: dict[str, object] = {
            "query": normalized_query,
            "count": count,
            "need_content": need_content,
        }
        if original_question:
            trimmed_question = original_question.strip()
            if trimmed_question:
                payload["ori_question"] = trimmed_question[:128]

        timeout = httpx.Timeout(
            connect=self._connect_timeout_seconds,
            read=self._read_timeout_seconds,
            write=self._read_timeout_seconds,
            pool=self._connect_timeout_seconds,
        )
        with httpx.Client(
            timeout=timeout,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            for attempt in range(1, self._max_attempts + 1):
                try:
                    response = client.post(
                        f"{self._base_url}/search",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if attempt < self._max_attempts:
                        self._sleep(self._backoff_seconds * attempt)
                        continue
                    raise DeepSeekSearchError("DeepSeek Search API 请求超时或网络错误") from exc

                if response.status_code in _RETRYABLE_STATUSES and attempt < self._max_attempts:
                    self._sleep(self._backoff_seconds * attempt)
                    continue
                if response.status_code >= 400:
                    raise DeepSeekSearchError(_status_message(response.status_code))
                if not 200 <= response.status_code < 300:
                    raise DeepSeekSearchError(
                        f"DeepSeek Search API 返回 HTTP {response.status_code}"
                    )
                try:
                    body = response.json()
                except ValueError as exc:
                    raise DeepSeekSearchError("DeepSeek Search API 返回格式无效") from exc
                return _parse_results(body)

        raise DeepSeekSearchError("DeepSeek Search API 请求失败")


def _status_message(status_code: int) -> str:
    if status_code == 401:
        return "DeepSeek Search API 鉴权失败"
    if status_code == 402:
        return "DeepSeek Search API 余额不足"
    if status_code == 429:
        return "DeepSeek Search API 请求过于频繁"
    return f"DeepSeek Search API 返回 HTTP {status_code}"


def _parse_results(body: object) -> list[DeepSeekSearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise DeepSeekSearchError("DeepSeek Search API 返回格式无效")
    results: list[DeepSeekSearchResult] = []
    for item in body["results"]:
        try:
            results.append(DeepSeekSearchResult.model_validate(item))
        except ValidationError as exc:
            raise DeepSeekSearchError("DeepSeek Search API 返回格式无效") from exc
    return results


def build_deepseek_search_client(settings: Settings) -> DeepSeekSearchClient:
    """Build the DeepSeek Search client from application settings."""

    return DeepSeekSearchClient(
        base_url=settings.effective_search_base_url,
        api_key=settings.effective_search_api_key,
        connect_timeout_seconds=settings.external_connect_timeout_seconds,
        read_timeout_seconds=settings.search_timeout_seconds,
        max_attempts=settings.external_max_attempts,
        backoff_seconds=settings.external_retry_backoff_seconds,
    )
