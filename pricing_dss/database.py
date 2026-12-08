"""Engine and session handling."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from pricing_dss.config import DATA_DIR, DATABASE_URL
from pricing_dss.models import Base

DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL)
# expire_on_commit=False: this app reads far more than it writes, and committing would
# otherwise expire every loaded attribute, so touching an object after its session closed
# raises DetachedInstanceError.
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def create_all() -> None:
    Base.metadata.create_all(engine)


def reset_schema() -> None:
    """Drop and recreate every table. This is what makes the loader idempotent."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@contextmanager
def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
