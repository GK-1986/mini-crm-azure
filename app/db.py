"""Connexion PostgreSQL (les modèles CRM arrivent à l'étape 2)."""
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import get_settings


@lru_cache
def get_engine() -> Engine | None:
    url = get_settings().database_url
    if url is None:
        return None
    return create_engine(url, pool_pre_ping=True, pool_size=5)


def check_database() -> str:
    engine = get_engine()
    if engine is None:
        return "non configurée"
    with engine.connect() as conn:
        version = conn.execute(text("select version()")).scalar_one()
    return version.split(",")[0]
