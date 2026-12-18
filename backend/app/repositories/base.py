from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import Base


class SqlAlchemyRepository[ModelT: Base]:
    """Small typed base for SQLAlchemy-backed repositories.

    Repositories stage changes with ``flush`` and never commit; the caller
    controls transaction boundaries.
    """

    model: type[ModelT]

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, entity: ModelT) -> ModelT:
        """Add an entity and make its database-generated values available."""

        self.session.add(entity)
        self.session.flush()
        return entity

    def get(self, entity_id: UUID) -> ModelT | None:
        """Return an entity by primary key."""

        return self.session.get(self.model, entity_id)

    def list(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        """Return a limited page of entities."""

        statement = select(self.model).limit(limit).offset(offset)
        return list(self.session.scalars(statement))

    def delete(self, entity: ModelT) -> None:
        """Delete an entity and flush the change."""

        self.session.delete(entity)
        self.session.flush()
