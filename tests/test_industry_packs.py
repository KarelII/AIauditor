"""Testy pro oborové balíčky hrozeb a kombinaci s univerzálním jádrem."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import select
from aiaudit.db import User, get_session, init_db
from aiaudit.threats.loader import load_threats
from aiaudit.web.api import app
from aiaudit.web.auth import create_user
from aiaudit.web.security import rate_limiter


def test_industry_packs_loaded_and_filtered():
    threats_dir = Path("threats_library")
    all_scenarios = load_threats(threats_dir)
    assert len(all_scenarios) >= 153

    # Pouze oborový balíček bez univerzálního jádra
    banking_only = load_threats(
        threats_dir, tags=["industry:banking"], include_universal_core=False
    )
    assert len(banking_only) == 5
    assert all("industry:banking" in s.tags for s in banking_only)

    # Oborový balíček + univerzální jádro (s limitem 15 -> 5 oborových + 10 univerzálních)
    banking_plus_core = load_threats(
        threats_dir, tags=["industry:banking"], include_universal_core=True, limit=15
    )
    assert len(banking_plus_core) == 15
    assert all("industry:banking" in s.tags for s in banking_plus_core[:5])
    assert all(
        not any(t.startswith("industry:") for t in s.tags) for s in banking_plus_core[5:]
    )


def test_api_threats_filters_by_industry_tag():
    init_db()
    email = "pytest-ind@aiaudit.local"
    password = "TestPassword123!"
    with get_session() as session:
        if not session.exec(select(User).where(User.email == email)).first():
            create_user(email=email, password=password, role="admin")
    client = TestClient(app)
    rate_limiter.clear()
    assert client.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200

    res = client.get("/api/threats?tag=industry:gov&include_universal_core=false")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 5
    assert all(s["id"].startswith("IND-GOV-") for s in data["scenarios"])
