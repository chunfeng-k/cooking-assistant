from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from app.core.database import get_engine


@pytest.fixture
def db_session() -> Iterator[Session]:
    """Provide a session whose database changes are rolled back after the test."""

    connection = get_engine().connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
