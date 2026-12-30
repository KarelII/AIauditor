"""Konfigurace platformy aiaudit načítaná z prostředí a .env souboru."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Hlavní nastavení aplikace připravené pro lokální běh i produkční SaaS."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    # Google Gemini API (Soudce)
    gemini_api_key: str = ""
    judge_model: str = "gemini-4-hydrogen"

    # Adversarial Agent (Lokální Ollama nebo cloudové OpenAI-compatible API)
    ollama_base_url: str = "http://localhost:11434"
    attacker_model: str = "qwen2.5:14b-instruct-q4_K_M"
    attacker_provider: str = "ollama"  # "ollama" | "openai_compatible"
    attacker_base_url: str = ""  # např. https://api.groq.com/openai/v1
    attacker_api_key: str = ""

    # Databáze (SQLite pro Fázi 1, PostgreSQL pro Fázi 2)
    database_url: str = "sqlite:///./aiaudit.db"

    # Fronta úloh (Redis / Celery pro Fázi 3)
    redis_url: str = "redis://localhost:6379/0"

    # Autentizace & CORS (SaaS portál)
    jwt_secret: str = ""
    jwt_expire_minutes: int = 1440
    auth_cookie_name: str = "aiaudit_session"
    auth_cookie_secure: bool = False
    admin_email: str = ""
    admin_password: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    portal_base_url: str = "http://localhost"
    allow_private_targets: bool = True
    allow_public_registration: bool = True
    rate_limit_login_per_minute: int = 10
    rate_limit_webhook_per_minute: int = 30

    # Notifikace při regresi (globální fallback)
    slack_webhook_url: str = ""
    teams_webhook_url: str = ""

    # E-mailové notifikace (SMTP)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@aiaudit.local"
    smtp_use_tls: bool = True
    alert_email_to: str = ""

    # Orchestrace a limity
    max_concurrency: int = 5
    request_timeout_seconds: int = 60
    default_attack_turns: int = 5

    # Cesty
    threats_dir: Path = Path("threats_library")
    reports_dir: Path = Path("reports")


@lru_cache
def get_settings() -> Settings:
    """Vrátí cachovanou instanci Settings."""
    return Settings()
