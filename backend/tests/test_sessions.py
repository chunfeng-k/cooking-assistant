from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.user import User
from app.repositories import UserRepository
from app.services.sessions import (
    SessionService,
    create_session_token,
    hash_session_token,
)


def test_session_service_hashes_tokens_and_authenticates(db_session: Session) -> None:
    service = SessionService(db_session)
    issued = service.create_anonymous_session()

    assert len(issued.token) >= 43
    assert issued.user.anonymous_token_hash == hash_session_token(issued.token)
    assert issued.user.anonymous_token_hash != issued.token
    assert issued.idle_timeout_days == get_settings().session_ttl_days

    stored = UserRepository(db_session).get_by_token_hash(hash_session_token(issued.token))
    assert stored is issued.user
    assert service.authenticate(issued.token) is issued.user


def test_session_service_rejects_expired_and_unknown_tokens(db_session: Session) -> None:
    service = SessionService(db_session)
    issued = service.create_anonymous_session()
    issued.user.last_active_at = datetime.now(UTC) - timedelta(days=issued.idle_timeout_days + 1)
    db_session.flush()

    assert service.authenticate(issued.token) is None
    assert service.authenticate("not-a-real-token") is None
    assert service.authenticate("") is None


def test_http_session_issue_and_revoke(api_client: TestClient, db_session: Session) -> None:
    response = api_client.post("/api/v1/sessions")

    assert response.status_code == 201
    payload = response.json()
    assert payload["token_type"] == "Bearer"
    assert payload["idle_timeout_days"] == get_settings().session_ttl_days
    token = payload["token"]

    user = UserRepository(db_session).get_by_token_hash(hash_session_token(token))
    assert user is not None
    assert user.anonymous_token_hash != token
    user_id = user.id

    revoke = api_client.delete(
        "/api/v1/sessions/current",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert revoke.status_code == 204
    assert db_session.get(User, user_id) is None

    again = api_client.delete(
        "/api/v1/sessions/current",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert again.status_code == 401
    assert again.json()["error"]["code"] == "UNAUTHORIZED"
    assert again.json()["error"]["request_id"]


def test_protected_endpoint_rejects_missing_or_invalid_bearer_token(
    api_client: TestClient,
) -> None:
    missing = api_client.delete("/api/v1/sessions/current")
    invalid = api_client.delete(
        "/api/v1/sessions/current",
        headers={"Authorization": "Bearer definitely-not-a-session"},
    )
    wrong_scheme = api_client.delete(
        "/api/v1/sessions/current",
        headers={"Authorization": "Basic abc"},
    )

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert wrong_scheme.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"
    assert missing.headers["www-authenticate"] == "Bearer"


def test_expired_http_token_is_rejected(api_client: TestClient, db_session: Session) -> None:
    token = create_session_token()
    old_time = datetime.now(UTC) - timedelta(days=get_settings().session_ttl_days + 1)
    db_session.add(
        User(
            anonymous_token_hash=hash_session_token(token),
            token_created_at=old_time,
            last_active_at=old_time,
        )
    )
    db_session.flush()

    response = api_client.delete(
        "/api/v1/sessions/current",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
