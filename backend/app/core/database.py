"""SQLAlchemy 2.0 engine, session factory and declarative base."""
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

def _make_engine():
    s = get_settings()
    kw: dict = {"pool_pre_ping": True}
    if not s.database_url.startswith("sqlite"):
        # Hosted Postgres (e.g. Supabase) caps connections: keep the pool small per process.
        kw.update(pool_size=s.db_pool_size, max_overflow=s.db_max_overflow, pool_recycle=1800)
        if ":6543/" in s.database_url:
            # Supabase transaction pooler (pgbouncer): server-side prepared statements are not supported.
            kw["connect_args"] = {"prepare_threshold": None}
    return create_engine(s.database_url, **kw)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


def get_session_factory():
    """Dependency for code that needs its own short-lived sessions (WebSocket ticker). Overridable in tests."""
    return SessionLocal
