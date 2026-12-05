"""Database engine, session factory and commit helper.

The connection URL is built from the ``DATABASE_*`` environment variables. Their defaults
target the development database started by ``docker-compose.dev.yml`` (``localhost:5433``);
Docker Compose overrides them to reach the ``postgres`` service.

The engine is created at import time but does not connect until first use, so importing
this module (in tests, Alembic or the documentation build) needs no running database.
"""

import logging
import os

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.exc import StaleDataError

log = logging.getLogger(__name__)

#: 409 detail when a row changed or disappeared since the client (or the request) read it.
CONCURRENT_CHANGE_DETAIL = "The data was modified or deleted by another request; reload it and retry."

DB_USER = os.environ.get("DATABASE_USER", "admin")
DB_PASSWORD = os.environ.get("DATABASE_PASSWORD")
DB_HOST = os.environ.get("DATABASE_HOST", "localhost")
DB_PORT = os.environ.get("DATABASE_PORT", "5433")
DB_NAME = os.environ.get("DATABASE_NAME", "kitt")

#: SQLAlchemy URL assembled from the ``DATABASE_*`` variables.
SQLALCHEMY_DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

#: Process-wide engine (connection pool). Connects lazily.
engine = create_engine(SQLALCHEMY_DATABASE_URL)
#: Session factory used by :func:`get_db` and :mod:`backend.migrate`.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    """FastAPI dependency yielding a SQLAlchemy session, closed after the request.

    Declare it with ``db: Session = Depends(get_db)``. Tests override it with an in-memory
    SQLite session (``api.dependency_overrides[get_db] = ...``).

    Yields:
        A new :class:`~sqlalchemy.orm.Session` bound to :data:`engine`.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def commit_or_conflict(db: Session) -> None:
    """Commit the session, turning constraint violations and concurrent changes into an HTTP 409.

    A unique / foreign-key / check constraint violation is rolled back and reported to the
    client with a generic message; the database error itself only goes to the logs (it
    may reveal schema details). So is a :class:`~sqlalchemy.orm.exc.StaleDataError`: the
    row was updated (version changed) or deleted by another request between this
    request's read and its write. Any other SQLAlchemy error is rolled back and re-raised,
    so the generic 500 handler of :mod:`backend.api.observability` deals with it.

    Args:
        db: The session to commit.

    Raises:
        fastapi.HTTPException: 409 on :class:`~sqlalchemy.exc.IntegrityError` or
            :class:`~sqlalchemy.orm.exc.StaleDataError`.
        sqlalchemy.exc.SQLAlchemyError: Any other database error, after rollback.
    """
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        log.warning("integrity error: %s", e.orig)
        raise HTTPException(
            status_code=409, detail="The request conflicts with existing data (duplicate or invalid reference)."
        ) from e
    except StaleDataError as e:
        db.rollback()
        log.warning("concurrent modification: %s", e)
        raise HTTPException(status_code=409, detail=CONCURRENT_CHANGE_DETAIL) from e
    except SQLAlchemyError:
        db.rollback()
        raise
