"""Správa databázového připojení (SQLite -> PostgreSQL ready)."""

from functools import lru_cache
from sqlalchemy import inspect, text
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

    # Lehká migrace pro existující SQLite / PostgreSQL databáze
    inspector = inspect(engine)
    if "client_projects" in inspector.get_table_names():
        proj_cols = {c["name"] for c in inspector.get_columns("client_projects")}
        with engine.begin() as conn:
            if "webhook_secret" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN webhook_secret VARCHAR DEFAULT ''")
                )
            if "slack_webhook_url" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN slack_webhook_url VARCHAR DEFAULT ''")
                )
            if "teams_webhook_url" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN teams_webhook_url VARCHAR DEFAULT ''")
                )
            if "alert_email" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN alert_email VARCHAR DEFAULT ''")
                )
            if "target_api_key" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN target_api_key VARCHAR DEFAULT ''")
                )
            if "target_headers_json" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN target_headers_json VARCHAR DEFAULT '{}'")
                )
            if "connector_config_json" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN connector_config_json VARCHAR DEFAULT '{}'")
                )
            if "organization_id" not in proj_cols:
                conn.execute(
                    text("ALTER TABLE client_projects ADD COLUMN organization_id INTEGER")
                )

    if "users" in inspector.get_table_names():
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "organization_id" not in user_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN organization_id INTEGER"))

    if "audit_runs" in inspector.get_table_names():
        run_cols_pg = {c["name"] for c in inspector.get_columns("audit_runs")}
        if "organization_id" not in run_cols_pg:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE audit_runs ADD COLUMN organization_id INTEGER"))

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
            if "error_message" not in cols:
                conn.execute(
                    text("ALTER TABLE audit_runs ADD COLUMN error_message VARCHAR DEFAULT ''")
                )
    elif "audit_runs" in inspector.get_table_names():
        run_cols = {c["name"] for c in inspector.get_columns("audit_runs")}
        if "error_message" not in run_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE audit_runs ADD COLUMN error_message VARCHAR DEFAULT ''")
                )


def get_session() -> Session:
    """Vrátí novou DB session (expire_on_commit=False pro bezpečný přístup mimo session)."""
    return Session(get_engine(), expire_on_commit=False)
