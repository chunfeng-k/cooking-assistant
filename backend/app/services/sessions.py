from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.user import User
from app.repositories import UserRepository


def create_session_token() -> str:
    """Create an opaque token with at least 256 bits of entropy."""

    return token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Hash a session token before storing or looking it up."""

    return sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class IssuedSession:
    """A freshly issued anonymous session."""

    token: str
    user: User
    idle_timeout_days: int


class SessionService:
    """Create, authenticate, and revoke anonymous sessions."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.idle_timeout_days = get_settings().session_ttl_days

    def create_anonymous_session(self) -> IssuedSession:
        """Create a user row that stores only the token hash."""

        token = create_session_token()
        now = datetime.now(UTC)
        user = self.users.add(
            User(
                anonymous_token_hash=hash_session_token(token),
                token_created_at=now,
                last_active_at=now,
            )
        )
        return IssuedSession(
            token=token,
            user=user,
            idle_timeout_days=self.idle_timeout_days,
        )

    def authenticate(self, token: str) -> User | None:
        """Return the matching active user and refresh their activity time."""

        if not token:
            return None
        user = self.users.get_by_token_hash(hash_session_token(token))
        if user is None:
            return None

        now = datetime.now(UTC)
        expires_before = now - timedelta(days=self.idle_timeout_days)
        if user.last_active_at < expires_before:
            return None

        user.last_active_at = now
        return user

    def revoke(self, user: User) -> None:
        """Delete an anonymous user and revoke its session token."""

        self.users.delete(user)
