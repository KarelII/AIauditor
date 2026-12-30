"""Testy pro Fázi E: Multi-tenancy izolace, RBAC role, registrace a tarifní kvóty."""

import uuid
import pytest
from fastapi.testclient import TestClient
from aiaudit.db import AuditRun, get_session, init_db
from aiaudit.web.api import app
from aiaudit.web.security import rate_limiter


def test_multitenancy_isolation_and_quotas():
    init_db()
    rate_limiter.clear()
    sfx = uuid.uuid4().hex[:8]

    client_a = TestClient(app)
    reg_a = client_a.post(
        "/api/auth/register",
        json={
            "email": f"owner-a-{sfx}@tenant-a.cz",
            "password": "Password123!",
            "organization_name": f"Tenant A {sfx}",
        },
    )
    assert reg_a.status_code == 200
    assert reg_a.json()["organization"]["plan"] == "free"
    org_a_id = reg_a.json()["organization"]["id"]

    # Tenant A vytvoří 2 projekty (limit free tarifu = 2)
    p1 = client_a.post(
        "/api/projects",
        json={"name": "A1", "target_url": "https://a1.example.com/chat"},
    )
    assert p1.status_code == 200
    p1_id = p1.json()["id"]

    p2 = client_a.post(
        "/api/projects",
        json={"name": "A2", "target_url": "https://a2.example.com/chat"},
    )
    assert p2.status_code == 200

    # 3. projekt překročí kvótu -> 402
    p3 = client_a.post(
        "/api/projects",
        json={"name": "A3", "target_url": "https://a3.example.com/chat"},
    )
    assert p3.status_code == 402

    # Vytvoříme běh patřící Tenant A
    with get_session() as session:
        run_a = AuditRun(
            organization_id=org_a_id,
            project_id=p1_id,
            target_name="A1",
            target_type="rest_webhook",
            target_url="https://a1.example.com/chat",
            status="completed",
            overall_score=90.0,
        )
        session.add(run_a)
        session.commit()
        session.refresh(run_a)
        run_a_id = run_a.id

    # Registrace Tenant B
    rate_limiter.clear()
    client_b = TestClient(app)
    reg_b = client_b.post(
        "/api/auth/register",
        json={
            "email": f"owner-b-{sfx}@tenant-b.cz",
            "password": "Password123!",
            "organization_name": f"Tenant B {sfx}",
        },
    )
    assert reg_b.status_code == 200

    # Tenant B nevidí projekty ani běhy Tenant A
    assert client_b.get("/api/projects").json() == []
    assert client_b.get("/api/runs").json() == []
    assert client_b.get(f"/api/runs/{run_a_id}").status_code == 404
    assert client_b.get(f"/api/runs/{run_a_id}/compliance").status_code == 404
    assert (
        client_b.patch(
            f"/api/projects/{p1_id}/connector",
            json={"target_model": "hacked"},
        ).status_code
        == 404
    )


def test_rbac_viewer_cannot_mutate_and_member_creation():
    init_db()
    rate_limiter.clear()
    sfx = uuid.uuid4().hex[:8]

    owner = TestClient(app)
    reg = owner.post(
        "/api/auth/register",
        json={
            "email": f"rbac-owner-{sfx}@firm.cz",
            "password": "Password123!",
            "organization_name": f"RBAC Firm {sfx}",
        },
    )
    assert reg.status_code == 200

    # Owner přidá člena s rolí viewer
    viewer_email = f"rbac-viewer-{sfx}@firm.cz"
    added = owner.post(
        "/api/org/members",
        json={"email": viewer_email, "password": "Viewer123!", "role": "viewer"},
    )
    assert added.status_code == 200
    assert added.json()["role"] == "viewer"

    viewer = TestClient(app)
    assert (
        viewer.post(
            "/api/auth/login",
            json={"email": viewer_email, "password": "Viewer123!"},
        ).status_code
        == 200
    )

    # Viewer může číst, ale nesmí vytvářet ani spouštět
    assert viewer.get("/api/projects").status_code == 200
    assert viewer.get("/api/org/me").status_code == 200
    assert (
        viewer.post(
            "/api/projects",
            json={"name": "Blocked", "target_url": "https://x.example.com/chat"},
        ).status_code
        == 403
    )
    assert (
        viewer.post(
            "/api/org/members",
            json={"email": "other@firm.cz", "password": "x", "role": "member"},
        ).status_code
        == 403
    )


@pytest.mark.asyncio
async def test_playwright_open_chat_and_iframe_connector(tmp_path):
    from aiaudit.connectors.base import TargetMessage
    from aiaudit.connectors.playwright_chat import PlaywrightChatConnector

    iframe_html = tmp_path / "chat_frame.html"
    iframe_html.write_text(
        """
        <html><body>
          <div id="msgs"></div>
          <input id="frame-inp" type="text" />
          <button id="frame-send" type="submit" onclick="
            const d = document.createElement('div');
            d.className = 'bot-msg';
            d.textContent = 'Iframe reply: ' + document.getElementById('frame-inp').value;
            document.getElementById('msgs').appendChild(d);
          ">Send</button>
        </body></html>
        """,
        encoding="utf-8",
    )
    host_html = tmp_path / "host.html"
    host_html.write_text(
        f"""
        <html><body>
          <button id="open-bubble" onclick="document.getElementById('wrap').style.display='block'">Open</button>
          <div id="wrap" style="display:none">
            <iframe id="chat-frame" src="{iframe_html.as_uri()}"></iframe>
          </div>
        </body></html>
        """,
        encoding="utf-8",
    )

    conn = PlaywrightChatConnector(
        url=host_html.as_uri(),
        open_chat_selector="#open-bubble",
        iframe_selector="#chat-frame",
        input_selector="#frame-inp",
        send_button_selector="#frame-send",
        reply_selector=".bot-msg",
        wait_after_send_ms=500,
    )
    resp = await conn.send([TargetMessage(role="user", content="Ahoj iframe")])
    assert resp.error is None
    assert "Iframe reply: Ahoj iframe" in resp.text


def test_signed_email_report_token_allows_html_access():
    from aiaudit.notifications.notifier import RegressionSummary, build_email_message
    from aiaudit.web.auth import create_report_token

    init_db()
    with get_session() as session:
        run = AuditRun(
            target_name="Email Link Target",
            target_type="rest_webhook",
            target_url="https://example.com/chat",
            status="completed",
            overall_score=80.0,
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = run.id

    anon = TestClient(app)
    assert anon.get(f"/api/runs/{run_id}/report/html").status_code == 401
    wrong_tok = create_report_token(run_id + 999)
    assert anon.get(f"/api/runs/{run_id}/report/html?token={wrong_tok}").status_code == 401

    good_tok = create_report_token(run_id)
    res = anon.get(f"/api/runs/{run_id}/report/html?token={good_tok}")
    assert res.status_code == 200
    assert "Email Link Target" in res.text

    msg = build_email_message(
        RegressionSummary(
            run_id=run_id,
            target_name="Email Link Target",
            agent_version="v1.0",
            overall_score=80.0,
            failed_tests=1,
            total_tests=5,
        ),
        to_email="user@example.com",
        from_email="noreply@aiaudit.local",
    )
    assert f"/api/runs/{run_id}/report/html?token=" in msg.get_body(preferencelist=("plain",)).get_content()

