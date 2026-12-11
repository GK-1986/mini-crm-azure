"""Connexion à la base (PostgreSQL sur Azure, SQLite pour les tests)."""
from collections.abc import Iterator
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine | None:
    url = get_settings().database_url
    if url is None:
        return None
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return create_engine(url, pool_pre_ping=True, pool_size=5)


@lru_cache
def _session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Crée les tables manquantes (suffisant pour une démo, sans migrations)."""
    engine = get_engine()
    if engine is not None:
        from app import models  # noqa: F401  enregistre les modèles

        Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    engine = get_engine()
    if engine is None:
        raise HTTPException(503, "Base de données non configurée")
    session = _session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


def check_database() -> str:
    engine = get_engine()
    if engine is None:
        return "non configurée"
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            return "SQLite " + conn.execute(text("select sqlite_version()")).scalar_one()
        version = conn.execute(text("select version()")).scalar_one()
    return version.split(",")[0]
