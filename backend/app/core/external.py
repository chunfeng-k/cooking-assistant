from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx


class ExternalHttpError(Exception):
    """Raised when an external HTTP operation cannot complete safely."""


class UnsafeUrlError(ExternalHttpError):
    """Raised when a URL violates the outbound URL policy."""


@dataclass(frozen=True, slots=True)
class ExternalHttpResponse:
    """A bounded text response from the safe external HTTP client."""

    url: str
    status_code: int
    content_type: str | None
    text: str


class _RetryableHttpError(Exception):
    """Internal marker for transient upstream status codes."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"retryable HTTP status {status_code}")
        self.status_code = status_code


_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}


def _is_public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        address.is_global
        and not address.is_private
        and not address.is_loopback
        and not address.is_link_local
        and not address.is_multicast
        and not address.is_reserved
        and not address.is_unspecified
    )


def validate_public_https_url(url: str) -> str:
    """Validate an HTTPS URL and reject private, loopback, and reserved targets."""

    if not url or len(url) > 2048:
        raise UnsafeUrlError("URL 为空或过长")
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise UnsafeUrlError("URL 格式无效") from exc
    if parsed.scheme.lower() != "https":
        raise UnsafeUrlError("仅允许 https URL")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeUrlError("URL 不得包含用户名或密码")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeUrlError("URL 缺少主机名")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise UnsafeUrlError("URL 端口无效") from exc
    if not 1 <= port <= 65535:
        raise UnsafeUrlError("URL 端口无效")

    try:
        literal_address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            addresses = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise UnsafeUrlError(f"无法解析主机名：{hostname}") from exc
        if not addresses:
            raise UnsafeUrlError(f"无法解析主机名：{hostname}") from None
        for info in addresses:
            address_text = info[4][0]
            if not isinstance(address_text, str):
                raise UnsafeUrlError("主机解析结果无效") from None
            try:
                address = ipaddress.ip_address(address_text)
            except ValueError as exc:
                raise UnsafeUrlError("主机解析结果无效") from exc
            if not _is_public_address(address):
                raise UnsafeUrlError(f"目标主机解析到非公网地址：{hostname}") from None
    else:
        if not _is_public_address(literal_address):
            raise UnsafeUrlError("目标地址不是公网地址")

    return url


class ExternalHttpClient:
    """Perform bounded, redirect-safe HTTPS GET requests with limited retries."""

    def __init__(
        self,
        *,
        connect_timeout_seconds: float,
        read_timeout_seconds: float,
        max_attempts: int,
        retry_backoff_seconds: float,
        max_redirects: int,
        max_response_bytes: int,
        user_agent: str = "CookingAssistant/0.1",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._max_attempts = max_attempts
        self._retry_backoff_seconds = retry_backoff_seconds
        self._max_redirects = max_redirects
        self._max_response_bytes = max_response_bytes
        self._sleep = sleep
        timeout = httpx.Timeout(
            connect=connect_timeout_seconds,
            read=read_timeout_seconds,
            write=read_timeout_seconds,
            pool=connect_timeout_seconds,
        )
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
            },
        )

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""

        self._client.close()

    def __enter__(self) -> ExternalHttpClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def fetch_https(self, url: str) -> ExternalHttpResponse:
        """Fetch a public HTTPS URL with bounded retries and response size."""

        validate_public_https_url(url)
        last_error: Exception | None = None
        for attempt in range(self._max_attempts):
            try:
                return self._fetch_once(url)
            except (_RetryableHttpError, httpx.HTTPError) as exc:
                last_error = exc
                if attempt + 1 < self._max_attempts:
                    self._sleep(self._retry_backoff_seconds * (attempt + 1))
        raise ExternalHttpError(
            f"外部请求失败或超时（已尝试 {self._max_attempts} 次）"
        ) from last_error

    def _fetch_once(self, url: str) -> ExternalHttpResponse:
        current_url = url
        for redirect_count in range(self._max_redirects + 1):
            with self._client.stream("GET", current_url) as response:
                if response.status_code in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise ExternalHttpError("外部请求返回缺少 Location 的重定向")
                    if redirect_count >= self._max_redirects:
                        raise ExternalHttpError("外部请求重定向次数过多")
                    current_url = urljoin(current_url, location)
                    validate_public_https_url(current_url)
                    continue
                if response.status_code in _RETRYABLE_STATUSES:
                    raise _RetryableHttpError(response.status_code)
                if not 200 <= response.status_code < 300:
                    raise ExternalHttpError(f"外部请求失败：HTTP {response.status_code}")

                content = self._read_bounded(response)
                encoding = response.encoding or "utf-8"
                return ExternalHttpResponse(
                    url=str(response.url),
                    status_code=response.status_code,
                    content_type=response.headers.get("content-type"),
                    text=content.decode(encoding, errors="replace"),
                )
        raise ExternalHttpError("外部请求重定向次数过多")

    def _read_bounded(self, response: httpx.Response) -> bytes:
        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > self._max_response_bytes:
                raise ExternalHttpError("外部响应超过大小限制")
            chunks.append(chunk)
        return b"".join(chunks)
