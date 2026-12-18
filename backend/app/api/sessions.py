from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.schemas.session import SessionResponse
from app.services.sessions import SessionService

router = APIRouter(prefix="/api/v1", tags=["sessions"])


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_anonymous_session(session: SessionDep) -> SessionResponse:
    """Create a new anonymous session and return its opaque token once."""

    issued = SessionService(session).create_anonymous_session()
    session.commit()
    return SessionResponse(
        token=issued.token,
        idle_timeout_days=issued.idle_timeout_days,
    )


@router.delete(
    "/sessions/current",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def revoke_current_session(current_user: CurrentUser, session: SessionDep) -> Response:
    """Delete the current anonymous user and revoke the bearer token."""

    SessionService(session).revoke(current_user)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
