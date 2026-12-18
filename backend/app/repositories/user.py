from sqlalchemy import select

from app.models.user import User
from app.repositories.base import SqlAlchemyRepository


class UserRepository(SqlAlchemyRepository[User]):
    """Data-access operations for anonymous users."""

    model = User

    def get_by_token_hash(self, token_hash: str) -> User | None:
        """Find an anonymous user by the hash of their session token."""

        statement = select(User).where(User.anonymous_token_hash == token_hash)
        return self.session.scalar(statement)
