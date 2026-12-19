from collections.abc import Iterator, Sequence

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.api.recipes import get_recipe_explainer
from app.core.database import get_engine
from app.main import app
from app.schemas.recipe_match import RecipeMatchSummary
from app.services.recipe_matching import RecipeExplanationResult


class _NoopRecipeExplainer:
    def explain(
        self,
        summaries: Sequence[RecipeMatchSummary],
    ) -> RecipeExplanationResult:
        return RecipeExplanationResult(explanations={}, degraded=False)


@pytest.fixture
def db_session() -> Iterator[Session]:
    """Provide a session whose database changes are rolled back after the test."""

    connection = get_engine().connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def api_client(db_session: Session) -> Iterator[TestClient]:
    """Provide an HTTP client sharing the test transaction."""

    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_recipe_explainer] = lambda: _NoopRecipeExplainer()
    rate_limiter = getattr(app.state, "rate_limiter", None)
    if rate_limiter is not None:
        rate_limiter.clear()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
