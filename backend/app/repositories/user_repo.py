"""Repositories for User and RevokedToken persistence."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import UserRole
from app.models.auth import RevokedToken
from app.models.user import User


class UserRepository:
    """Data access methods for system users."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_username(self, username: str) -> User | None:
        stmt = select(User).where(User.username == username)
        return self.db.scalar(stmt)

    def list_all(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        stmt = select(User).order_by(User.created_at.asc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        self.db.refresh(user)
        return user

    def update_role(self, user: User, role: UserRole) -> User:
        user.role = role
        self.db.flush()
        self.db.refresh(user)
        return user


class RevokedTokenRepository:
    """Data access methods for revoked JWT IDs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def is_revoked(self, jti: str) -> bool:
        stmt = select(RevokedToken.id).where(RevokedToken.jti == jti)
        return self.db.scalar(stmt) is not None

    def revoke(self, token_row: RevokedToken) -> RevokedToken:
        self.db.add(token_row)
        self.db.flush()
        return token_row
