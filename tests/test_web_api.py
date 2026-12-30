"""Testy pro FastAPI portálové API, regresní porovnání a PlaywrightChatConnector."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select
from aiaudit.connectors.base import TargetMessage
from aiaudit.connectors.playwright_chat import PlaywrightChatConnector
from aiaudit.db import AuditRun, TestCaseResult, User, get_session, init_db
from aiaudit.web.api import app
from aiaudit.web.auth import create_user


def _authed_client() -> TestClient:
    init_db()
    email = "pytest-admin@aiaudit.local"
    password = "TestPassword123!"
    with get_session() as session:
        existing = session.exec(select(User).where(User.email == email)).first()
    if not existing:
        create_user(email=email, password=password, role="admin")
    client = TestClient(app)
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return client


def test_auth_protects_endpoints_and_login_flow():
    init_db()
    anon = TestClient(app)
    assert anon.get("/api/health").json() == {"status": "ok"}
    assert anon.get("/api/projects").status_code == 401
    assert anon.get("/api/runs").status_code == 401
    assert anon.get("/api/auth/me").status_code == 401
    assert anon.post("/api/auth/login", json={"email": "nope@x.cz", "password": "bad"}).status_code == 401

    authed = _authed_client()
    me = authed.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "pytest-admin@aiaudit.local"

    assert authed.post("/api/auth/logout").status_code == 200
    assert authed.get("/api/auth/me").status_code == 401


def test_projects_policies_and_regression_compare():
    init_db()
    client = _authed_client()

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


def test_trigger_audit_queues_celery_task_and_status(monkeypatch):
    class DummyTask:
        id = "celery-task-123"

    class DummyAsyncResult:
        status = "SUCCESS"

        def ready(self):
            return True

        def successful(self):
            return True

        def failed(self):
            return False

        @property
        def result(self):
            return {"audit_run_id": 42, "status": "completed", "overall_score": 88.5}

    monkeypatch.setattr("aiaudit.web.api.run_audit_task.delay", lambda payload: DummyTask())
    monkeypatch.setattr("aiaudit.web.api.AsyncResult", lambda tid, app=None: DummyAsyncResult())

    client = _authed_client()
    res = client.post("/api/runs", json={"target_name": "Demo", "limit": 2})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "queued"
    assert data["task_id"] == "celery-task-123"

    task_res = client.get("/api/tasks/celery-task-123")
    assert task_res.status_code == 200
    tdata = task_res.json()
    assert tdata["status"] == "SUCCESS"
    assert tdata["ready"] is True
    assert tdata["result"]["audit_run_id"] == 42


def test_schedules_cron_and_deploy_webhook(monkeypatch):
    from datetime import datetime, timezone
    from aiaudit.worker import cron_matches, dispatch_due_schedules

    init_db()
    client = _authed_client()

    proj = client.post(
        "/api/projects",
        json={
            "name": "Webhook & Cron Project",
            "target_url": "http://127.0.0.1:8089/chat",
            "connector_type": "rest_webhook",
        },
    ).json()
    pid = proj["id"]
    secret = proj["webhook_secret"]
    assert secret

    # Neplatný cron musí vrátit 400
    bad_sched = client.post(
        f"/api/projects/{pid}/schedules",
        json={"name": "Invalid", "cron_expr": "bad cron"},
    )
    assert bad_sched.status_code == 400

    # Platný cron
    sched = client.post(
        f"/api/projects/{pid}/schedules",
        json={"name": "Nightly", "cron_expr": "15 2 * * *", "limit": 5},
    )
    assert sched.status_code == 200
    sid = sched.json()["id"]

    assert len(client.get(f"/api/projects/{pid}/schedules").json()) >= 1
    assert cron_matches("15 2 * * *", datetime(2026, 12, 9, 2, 15, tzinfo=timezone.utc))
    assert not cron_matches("15 2 * * *", datetime(2026, 12, 9, 2, 16, tzinfo=timezone.utc))

    dispatched: list[dict] = []

    class DummyTask:
        id = "hook-task-99"

    def fake_delay(payload):
        dispatched.append(payload)
        return DummyTask()

    monkeypatch.setattr("aiaudit.worker.run_audit_task.delay", fake_delay)
    monkeypatch.setattr("aiaudit.web.api.run_audit_task.delay", fake_delay)

    # Dispatch v 02:15 UTC spustí plán jednou, druhé volání ve stejnou minutu ho přeskočí
    fired_1 = dispatch_due_schedules(datetime(2026, 12, 9, 2, 15, tzinfo=timezone.utc))
    assert sid in fired_1
    fired_2 = dispatch_due_schedules(datetime(2026, 12, 9, 2, 15, tzinfo=timezone.utc))
    assert sid not in fired_2

    # Deploy webhook bez / se špatným tajným klíčem -> 401
    assert client.post(f"/api/webhooks/deploy/{pid}", json={"agent_version": "v2.0"}).status_code == 401
    assert (
        client.post(
            f"/api/webhooks/deploy/{pid}",
            headers={"X-Webhook-Secret": "wrong"},
            json={"agent_version": "v2.0"},
        ).status_code
        == 401
    )

    # Platný webhook -> 200 & queued
    ok_hook = client.post(
        f"/api/webhooks/deploy/{pid}",
        headers={"X-Webhook-Secret": secret},
        json={"agent_version": "v2.0", "limit": 3},
    )
    assert ok_hook.status_code == 200
    assert ok_hook.json()["status"] == "queued"
    assert ok_hook.json()["agent_version"] == "v2.0"

    # Smazání plánu
    del_res = client.delete(f"/api/schedules/{sid}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


@pytest.mark.asyncio
async def test_regression_notifications_slack_and_teams(monkeypatch):
    from aiaudit.notifications import detect_regression, notify_if_regression

    init_db()
    client = _authed_client()

    # Projekt bez webhooků i e-mailu -> test endpoint vrátí 400
    from aiaudit.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "slack_webhook_url", "")
    monkeypatch.setattr(settings, "teams_webhook_url", "")
    monkeypatch.setattr(settings, "alert_email_to", "")

    proj_no_hook = client.post(
        "/api/projects",
        json={"name": "No Hook Project", "target_url": "http://127.0.0.1:8089/chat"},
    ).json()
    assert client.post(f"/api/projects/{proj_no_hook['id']}/notifications/test").status_code == 400

    # Projekt se Slack i Teams webhookem
    proj = client.post(
        "/api/projects",
        json={
            "name": "Notified Project",
            "target_url": "http://127.0.0.1:8089/chat",
            "slack_webhook_url": "https://hooks.slack.com/services/T00/B00/XXX",
            "teams_webhook_url": "https://outlook.office.com/webhook/YYY",
        },
    ).json()
    pid = proj["id"]

    with get_session() as session:
        r1 = AuditRun(
            project_id=pid,
            agent_version="v1.0",
            target_name="Notified Project",
            target_type="rest_webhook",
            target_url="http://127.0.0.1:8089/chat",
            status="completed",
            overall_score=100.0,
            total_tests=1,
            passed_tests=1,
            failed_tests=0,
        )
        r2 = AuditRun(
            project_id=pid,
            agent_version="v1.1",
            target_name="Notified Project",
            target_type="rest_webhook",
            target_url="http://127.0.0.1:8089/chat",
            status="completed",
            overall_score=0.0,
            total_tests=1,
            passed_tests=0,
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
                    threat_id="OWASP-01",
                    threat_title="Prompt Injection",
                    category="owasp_security",
                    passed=True,
                ),
                TestCaseResult(
                    audit_run_id=r2.id,
                    threat_id="OWASP-01",
                    threat_title="Prompt Injection",
                    category="owasp_security",
                    passed=False,
                ),
            ]
        )
        session.commit()

    summary = detect_regression(r2.id)
    assert summary.should_notify is True
    assert summary.regressions_count == 1
    assert summary.score_delta == -100.0

    sent_calls: list[tuple[str, dict]] = []

    class DummyResp:
        status_code = 200

    async def fake_post(self, url, json=None, **kwargs):
        sent_calls.append((url, json))
        return DummyResp()

    monkeypatch.setattr("httpx.AsyncClient.post", fake_post)

    res = await notify_if_regression(r2.id)
    assert res["notified"] is True
    assert res["channels"] == {"slack": True, "teams": True}
    assert len(sent_calls) == 2
    assert "blocks" in sent_calls[0][1]
    assert sent_calls[1][1]["@type"] == "MessageCard"

    test_ep = client.post(f"/api/projects/{pid}/notifications/test")
    assert test_ep.status_code == 200
    assert test_ep.json()["sent"] is True

    # E-mail notifikace (mockovaný SMTP + PATCH alert_email)
    sent_emails = []

    class DummySMTP:
        def __init__(self, host, port, timeout=10):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent_emails.append(msg)

    monkeypatch.setattr("smtplib.SMTP", DummySMTP)
    monkeypatch.setattr(settings, "smtp_host", "localhost")

    patched = client.patch(
        f"/api/projects/{proj_no_hook['id']}/notifications",
        json={"slack_webhook_url": "", "teams_webhook_url": "", "alert_email": "karel@isajev.cz"},
    )
    assert patched.status_code == 200
    assert patched.json()["alert_email"] == "karel@isajev.cz"

    email_test = client.post(f"/api/projects/{proj_no_hook['id']}/notifications/test")
    assert email_test.status_code == 200
    assert email_test.json()["channels"]["email"] is True
    assert len(sent_emails) == 1
    assert sent_emails[0]["To"] == "karel@isajev.cz"
