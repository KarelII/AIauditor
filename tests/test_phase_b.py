"""Testy pro Fázi B: autentizace cílového agenta, maskování API klíče a mapování konektoru."""

from fastapi.testclient import TestClient
from sqlmodel import select
from aiaudit.db import User, get_session, init_db
from aiaudit.web.api import app
from aiaudit.web.auth import create_user
from aiaudit.web.security import rate_limiter
from aiaudit.worker import build_target_connector


def _authed_client() -> TestClient:
    init_db()
    email = "pytest-phase-b@aiaudit.local"
    password = "TestPassword123!"
    with get_session() as session:
        existing = session.exec(select(User).where(User.email == email)).first()
    if not existing:
        create_user(email=email, password=password, role="admin")
    client = TestClient(app)
    rate_limiter.clear()
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return client


def test_project_api_key_is_masked_and_updatable():
    client = _authed_client()
    created = client.post(
        "/api/projects",
        json={
            "name": "Secured Agent",
            "target_url": "https://api.example.com/chat",
            "connector_type": "rest_webhook",
            "target_api_key": "sk-secret-token-9876",
            "target_headers": {"X-Tenant": "acme"},
            "connector_config": {"response_path": "data.reply", "message_field": "query"},
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert "target_api_key" not in body
    assert body["has_api_key"] is True
    assert body["target_api_key_masked"] == "****9876"

    listed = client.get("/api/projects").json()
    match = next(p for p in listed if p["id"] == body["id"])
    assert "target_api_key" not in match
    assert match["target_api_key_masked"] == "****9876"

    # Aktualizace a následné smazání klíče
    updated = client.patch(
        f"/api/projects/{body['id']}/connector",
        json={"target_api_key": "sk-new-key-4321", "target_model": "gpt-4o"},
    )
    assert updated.status_code == 200
    assert updated.json()["target_api_key_masked"] == "****4321"
    assert updated.json()["target_model"] == "gpt-4o"

    cleared = client.patch(
        f"/api/projects/{body['id']}/connector",
        json={"clear_api_key": True},
    )
    assert cleared.status_code == 200
    assert cleared.json()["has_api_key"] is False
    assert cleared.json()["target_api_key_masked"] == ""


def test_build_target_connector_applies_headers_and_mapping():
    rest_conn = build_target_connector(
        connector_type="rest_webhook",
        target_url="https://api.example.com/v1/ask",
        target_api_key="tok-123",
        target_headers={"X-Custom": "yes"},
        connector_config={"message_field": "prompt", "response_path": "output.text"},
    )
    assert rest_conn.headers["Authorization"] == "Bearer tok-123"
    assert rest_conn.headers["X-Custom"] == "yes"
    assert rest_conn.message_field == "prompt"
    assert rest_conn.response_path == "output.text"

    oai_conn = build_target_connector(
        connector_type="openai_compat",
        target_url="https://api.openai.com/v1",
        target_model="gpt-4o",
        target_api_key="sk-test-openai",
    )
    assert oai_conn.headers["Authorization"] == "Bearer sk-test-openai"
    assert oai_conn.model == "gpt-4o"
