from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.api.middleware import RateLimitMiddleware
from app.core.rate_limit import SlidingWindowRateLimiter


def test_rate_limiter_allows_within_limit_and_reports_retry_after() -> None:
    now = 0.0

    def clock() -> float:
        return now

    limiter = SlidingWindowRateLimiter(limit=2, window_seconds=60, clock=clock)

    assert limiter.check("client-a").allowed
    assert limiter.check("client-a").allowed

    blocked = limiter.check("client-a")
    assert not blocked.allowed
    assert blocked.retry_after_seconds == 60

    now = 60.0
    assert limiter.check("client-a").allowed


def test_rate_limiter_keeps_clients_separate() -> None:
    limiter = SlidingWindowRateLimiter(limit=1, window_seconds=60)

    assert limiter.check("client-a").allowed
    assert limiter.check("client-b").allowed
    assert not limiter.check("client-a").allowed


def test_rate_limit_middleware_returns_429_for_api_routes() -> None:
    rate_app = FastAPI()
    rate_app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=2, window_seconds=60),
    )

    @rate_app.get("/api/v1/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    @rate_app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(rate_app)

    assert client.get("/api/v1/ping").status_code == 200
    assert client.get("/api/v1/ping").status_code == 200

    blocked = client.get("/api/v1/ping")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"]
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert blocked.json()["error"]["request_id"]
    assert client.get("/health").status_code == 200


def test_rate_limit_middleware_respects_cors_outer_layer() -> None:
    rate_app = FastAPI()
    rate_app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=1, window_seconds=60),
    )
    rate_app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://frontend.test"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @rate_app.get("/api/v1/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(rate_app)
    assert (
        client.get(
            "/api/v1/ping",
            headers={"Origin": "http://frontend.test"},
        ).status_code
        == 200
    )

    blocked = client.get(
        "/api/v1/ping",
        headers={"Origin": "http://frontend.test"},
    )
    assert blocked.status_code == 429
    assert blocked.headers["access-control-allow-origin"] == "http://frontend.test"
