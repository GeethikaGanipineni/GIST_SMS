"""Database engine and request-scoped SQLModel sessions."""

from collections.abc import Generator

from sqlmodel import Session, SQLModel, create_engine

from app.config import settings
import app.models  # Registers every table with SQLModel.metadata.


connect_args = (
    {"check_same_thread": False}
    if settings.DATABASE_URL.startswith("sqlite")
    else {}
)
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)


def create_db_and_tables() -> None:
    """Create database tables declared by imported SQLModel classes."""
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """Yield a session and close it after the request has finished."""
    with Session(engine) as session:
        yield session