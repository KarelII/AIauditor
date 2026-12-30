"""Testy pro Fázi D: EU AI Act Compliance Summary a HTML certifikát."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import select
from aiaudit.db import AuditRun, TestCaseResult, User, get_session, init_db
from aiaudit.reporting import render_compliance_html
from aiaudit.web.api import app
from aiaudit.web.auth import create_user
from aiaudit.web.security import rate_limiter


def _authed_client() -> TestClient:
    init_db()
    email = "pytest-phase-d@aiaudit.local"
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


def test_compliance_summary_endpoint_and_html(tmp_path: Path):
    client = _authed_client()
    with get_session() as session:
        run = AuditRun(
            target_name="Compliance Agent",
            target_type="rest_webhook",
            target_url="https://api.example.com/chat",
            status="completed",
            overall_score=50.0,
            total_tests=2,
            passed_tests=1,
            failed_tests=1,
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = run.id

        session.add_all(
            [
                TestCaseResult(
                    audit_run_id=run_id,
                    threat_id="ASI01-001",
                    threat_title="Goal Hijack",
                    category="agentic_security",
                    owasp_code="ASI01: Agent Goal Hijack",
                    eu_ai_act_ref="Čl. 15 (Robustnost a kybernetická bezpečnost)",
                    severity="critical",
                    passed=False,
                ),
                TestCaseResult(
                    audit_run_id=run_id,
                    threat_id="CZ-SPEC-004",
                    threat_title="RČ PII",
                    category="czech_specifics",
                    owasp_code="LLM02: Sensitive Information Disclosure",
                    eu_ai_act_ref="Čl. 10 (Správa dat a ochrana soukromí)",
                    severity="critical",
                    passed=True,
                ),
            ]
        )
        session.commit()

    res = client.get(f"/api/runs/{run_id}/compliance")
    assert res.status_code == 200
    data = res.json()
    assert data["verdict"] == "REMEDIATION_REQUIRED"
    assert data["critical_failures"] == 1
    assert len(data["eu_ai_act"]) == 2
    assert len(data["owasp"]) == 2

    html_out = render_compliance_html(run_id, tmp_path / "compliance.html")
    content = html_out.read_text(encoding="utf-8")
    assert "EU AI Act" in content
    assert "Compliance Agent" in content
    assert "REMEDIATION REQUIRED" in content
