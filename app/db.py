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
        ajouter_colonnes_manquantes(engine)


def ajouter_colonnes_manquantes(engine: Engine) -> None:
    """Migration minimale : ajoute aux tables existantes les colonnes apparues dans le modèle.
    Les nouvelles colonnes sont facultatives (NULL), sans contrainte de clé étrangère."""
    from sqlalchemy import inspect

    inspecteur = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspecteur.has_table(table.name):
                continue
            existantes = {c["name"] for c in inspecteur.get_columns(table.name)}
            for col in table.columns:
                if col.name not in existantes:
                    type_sql = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {type_sql}'))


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
