from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.database import make_session
from app.core.exceptions import ApiError
from app.models.user import User
from app.services.sessions import SessionService


def get_session() -> Iterator[Session]:
    """Yield a request-scoped database session."""

    session = make_session()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_session)]


def extract_bearer_token(authorization: str | None) -> str | None:
    """Extract the token from an HTTP Bearer authorization header."""

    if not authorization:
        return None
    scheme, separator, credentials = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        return None
    token = credentials.strip()
    return token or None


def unauthorized_error() -> ApiError:
    """Build the standard unauthorized response."""

    return ApiError(
        code="UNAUTHORIZED",
        message="匿名会话无效或已过期",
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """Resolve the current anonymous user from the Bearer token."""

    token = extract_bearer_token(authorization)
    if token is None:
        raise unauthorized_error()

    service = SessionService(session)
    user = service.authenticate(token)
    if user is None:
        raise unauthorized_error()

    session.commit()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
