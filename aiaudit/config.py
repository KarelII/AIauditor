"""Konfigurace platformy aiaudit načítaná z prostředí a .env souboru."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Hlavní nastavení aplikace připravené pro lokální běh i produkční SaaS."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Gemini API (Soudce)
    gemini_api_key: str = ""
    judge_model: str = "gemini-4-hydrogen"

    # Lokální Ollama (Adversarial Agent)
    ollama_base_url: str = "http://localhost:11434"
    attacker_model: str = "qwen2.5:14b-instruct-q4_K_M"

    # Databáze (SQLite pro Fázi 1, PostgreSQL pro Fázi 2)
    database_url: str = "sqlite:///./aiaudit.db"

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
