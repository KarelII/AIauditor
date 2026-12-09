"""Správa databázového připojení (SQLite -> PostgreSQL ready)."""

from functools import lru_cache
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine
from aiaudit.config import get_settings


@lru_cache
def get_engine():
    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    return create_engine(settings.database_url, echo=False, connect_args=connect_args)


def init_db() -> None:
    """Vytvoří databázové tabulky a doplní chybějící sloupce při migraci ze SQLite Fáze 1."""
    from aiaudit.db import models  # noqa: F401

    engine = get_engine()
    SQLModel.metadata.create_all(engine)

    # Lehká migrace pro existující SQLite z Fáze 1
    if str(engine.url).startswith("sqlite"):
        with engine.begin() as conn:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(audit_runs)")).fetchall()
            }
            if "project_id" not in cols:
                conn.execute(text("ALTER TABLE audit_runs ADD COLUMN project_id INTEGER"))
            if "agent_version" not in cols:
                conn.execute(
                    text("ALTER TABLE audit_runs ADD COLUMN agent_version VARCHAR DEFAULT 'v1.0'")
                )


def get_session() -> Session:
    """Vrátí novou DB session (expire_on_commit=False pro bezpečný přístup mimo session)."""
    return Session(get_engine(), expire_on_commit=False)
