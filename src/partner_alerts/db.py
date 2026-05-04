from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from partner_alerts.config import Config
from partner_alerts.models import Base


def build_engine(config: Config):
    """Build the SQLAlchemy engine — the connection pool + dialect handler.
    One per app, shared by all sessions. `future=True` opts into 2.x semantics."""
    return create_engine(config.database_url, future=True)


def init_db(engine) -> None:
    """Create all tables if they don't exist. Idempotent.

    Good enough for a single-developer SQLite app; a Postgres app would use
    Alembic migrations instead so schema changes are versioned."""
    Base.metadata.create_all(engine)


def make_session_factory(engine):
    """`sessionmaker` returns a callable that produces new Session instances.

    `expire_on_commit=False` means objects you've loaded stay usable after
    commit. The default is True, which "expires" objects forcing SQLAlchemy
    to re-fetch attributes lazily on next access — fine but surprising."""
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(session_factory):
    """Open a session, commit on success, rollback on exception, always close.

    Usage:
        with session_scope(factory) as session:
            session.add(some_obj)
            # commit happens automatically on exit if no exception raised
    """
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# Engine = long-lived; owns the pool of connections.
# Session = short-lived; borrows a connection, does its work, returns it.