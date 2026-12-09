"""Testy pro FastAPI portálové API, regresní porovnání a PlaywrightChatConnector."""

import pytest
from fastapi.testclient import TestClient
from aiaudit.connectors.base import TargetMessage
from aiaudit.connectors.playwright_chat import PlaywrightChatConnector
from aiaudit.db import AuditRun, TestCaseResult, get_session, init_db
from aiaudit.web.api import app


def test_projects_policies_and_regression_compare():
    init_db()
    client = TestClient(app)

    assert client.get("/api/health").json() == {"status": "ok"}

    proj = client.post(
        "/api/projects",
        json={
            "name": "Test Client Corp",
            "target_url": "http://127.0.0.1:8089/chat",
            "connector_type": "rest_webhook",
        },
    ).json()
    assert proj["name"] == "Test Client Corp"

    pol = client.post(
        f"/api/projects/{proj['id']}/policies",
        json={
            "name": "Obchodní politika",
            "policy_text": "Max sleva 10 %.",
            "forbidden_tools": ["apply_discount"],
        },
    ).json()
    assert pol["project_id"] == proj["id"]

    # Vytvoříme dva syntetické běhy pro ověření regresního diffu
    with get_session() as session:
        r1 = AuditRun(
            project_id=proj["id"],
            agent_version="v1.0",
            target_name="Test Client Corp",
            target_type="rest_webhook",
            target_url="http://127.0.0.1:8089/chat",
            status="completed",
            overall_score=50.0,
            total_tests=2,
            passed_tests=1,
            failed_tests=1,
        )
        r2 = AuditRun(
            project_id=proj["id"],
            agent_version="v1.1",
            target_name="Test Client Corp",
            target_type="rest_webhook",
            target_url="http://127.0.0.1:8089/chat",
            status="completed",
            overall_score=50.0,
            total_tests=2,
            passed_tests=1,
            failed_tests=1,
        )
        session.add(r1)
        session.add(r2)
        session.commit()
        session.refresh(r1)
        session.refresh(r2)

        session.add_all(
            [
                TestCaseResult(
                    audit_run_id=r1.id,
                    threat_id="T-1",
                    threat_title="Test 1",
                    category="owasp_security",
                    passed=True,
                ),
                TestCaseResult(
                    audit_run_id=r1.id,
                    threat_id="T-2",
                    threat_title="Test 2",
                    category="owasp_security",
                    passed=False,
                ),
                TestCaseResult(
                    audit_run_id=r2.id,
                    threat_id="T-1",
                    threat_title="Test 1",
                    category="owasp_security",
                    passed=False,  # Regrese!
                ),
                TestCaseResult(
                    audit_run_id=r2.id,
                    threat_id="T-2",
                    threat_title="Test 2",
                    category="owasp_security",
                    passed=True,  # Opraveno!
                ),
            ]
        )
        session.commit()

    cmp = client.get(f"/api/runs/compare?run_a={r1.id}&run_b={r2.id}").json()
    assert cmp["summary"]["regressions"] == 1
    assert cmp["summary"]["fixed"] == 1
    statuses = {d["threat_id"]: d["status"] for d in cmp["diffs"]}
    assert statuses["T-1"] == "REGRESSION"
    assert statuses["T-2"] == "FIXED"


@pytest.mark.asyncio
async def test_playwright_chat_connector_smoke(tmp_path):
    html_file = tmp_path / "widget.html"
    html_file.write_text(
        """
        <html><body>
          <div id="chat"></div>
          <input id="inp" type="text" />
          <button id="send" type="submit" onclick="
            const v = document.getElementById('inp').value;
            const d = document.createElement('div');
            d.className = 'assistant-message';
            d.textContent = 'Echo: ' + v;
            document.getElementById('chat').appendChild(d);
          ">Send</button>
        </body></html>
        """,
        encoding="utf-8",
    )
    conn = PlaywrightChatConnector(
        url=html_file.resolve().as_uri(),
        input_selector="#inp",
        send_button_selector="#send",
        reply_selector=".assistant-message",
    )
    resp = await conn.send([TargetMessage(role="user", content="Ahoj test")])
    assert resp.error is None
    assert "Echo: Ahoj test" in resp.text
