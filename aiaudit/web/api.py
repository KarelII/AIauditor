"""FastAPI backend pro klientský portál, správu politik, spouštění auditů a regresní porovnání."""

from datetime import datetime, timezone
import hmac
import json
from typing import Any, Optional
from celery.result import AsyncResult
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlmodel import select
from aiaudit.config import get_settings
from aiaudit.db import (
    AuditRun,
    AuditSchedule,
    ClientProject,
    ConversationTurn,
    CustomPolicy,
    Organization,
    TestCaseResult,
    User,
    get_session,
    init_db,
)
from aiaudit.notifications import (
    RegressionSummary,
    send_email_notification,
    send_webhook_notifications,
)
from aiaudit.reporting import (
    build_compliance_summary,
    export_json_report,
    render_compliance_html,
    render_html_report,
    render_pdf_report,
)
from aiaudit.threats import load_threats
from aiaudit.web.auth import (
    authenticate_user,
    create_access_token,
    create_user,
    ensure_default_admin,
    ensure_default_organization,
    get_current_user,
    register_organization_and_owner,
    require_roles,
    verify_report_token,
)
from aiaudit.web.security import get_client_ip, rate_limiter, validate_target_url
from aiaudit.worker import celery_app, run_audit_task, validate_cron_expr

app = FastAPI(title="AI Auditing Platform API", version="0.2.0")
protected_router = APIRouter(dependencies=[Depends(get_current_user)])

_settings = get_settings()
_cors_origins = [o.strip() for o in _settings.cors_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _on_startup() -> None:
    init_db()
    ensure_default_admin()


class ProjectCreate(BaseModel):
    name: str
    description: str = ""
    target_url: str
    connector_type: str = "rest_webhook"
    target_model: str = "gpt-4o-mini"
    target_api_key: str = ""
    target_headers: dict[str, str] = Field(default_factory=dict)
    connector_config: dict[str, Any] = Field(default_factory=dict)
    slack_webhook_url: str = ""
    teams_webhook_url: str = ""
    alert_email: str = ""


class ProjectConnectorUpdate(BaseModel):
    target_url: Optional[str] = None
    connector_type: Optional[str] = None
    target_model: Optional[str] = None
    target_api_key: Optional[str] = None
    clear_api_key: bool = False
    target_headers: Optional[dict[str, str]] = None
    connector_config: Optional[dict[str, Any]] = None


def _mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 4:
        return "****"
    return f"****{secret[-4:]}"


def _serialize_project(proj: ClientProject) -> dict[str, Any]:
    data = proj.model_dump(exclude={"target_api_key"})
    data["has_api_key"] = bool(proj.target_api_key)
    data["target_api_key_masked"] = _mask_secret(proj.target_api_key)
    return data


class PolicyCreate(BaseModel):
    name: str
    policy_text: str
    forbidden_tools: list[str] = Field(default_factory=list)
    rag_context: str = ""


class AuditTriggerRequest(BaseModel):
    project_id: Optional[int] = None
    target_name: str = "Ad-hoc Target"
    target_url: str = "http://127.0.0.1:8089/chat"
    connector_type: str = "rest_webhook"
    target_model: str = "gpt-4o-mini"
    agent_version: str = "v1.0"
    category: Optional[str] = None
    mode: Optional[str] = None
    tag: Optional[str] = None
    include_universal_core: bool = True
    limit: Optional[int] = 10
    attack_turns: int = 3
    system_policy: str = ""


class ScheduleCreate(BaseModel):
    name: str
    cron_expr: str
    category: Optional[str] = None
    mode: Optional[str] = None
    limit: Optional[int] = 10
    attack_turns: int = 3
    is_active: bool = True


class DeployWebhookPayload(BaseModel):
    agent_version: str = "deploy"
    category: Optional[str] = None
    mode: Optional[str] = None
    limit: Optional[int] = 10
    attack_turns: int = 3


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    organization_name: str


class OrgMemberCreate(BaseModel):
    email: str
    password: str
    role: str = "member"


class ProjectNotificationsUpdate(BaseModel):
    slack_webhook_url: str = ""
    teams_webhook_url: str = ""
    alert_email: str = ""


def _get_project_for_user(session, project_id: int, current_user: User) -> ClientProject:
    proj = session.get(ClientProject, project_id)
    if not proj or proj.organization_id != current_user.organization_id:
        raise HTTPException(status_code=404, detail="Projekt nenalezen")
    return proj


def _get_run_for_user(session, run_id: int, current_user: User) -> AuditRun:
    run = session.get(AuditRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="AuditRun nenalezen")
    if run.organization_id is not None:
        if run.organization_id != current_user.organization_id:
            raise HTTPException(status_code=404, detail="AuditRun nenalezen")
        return run
    if run.project_id is not None:
        proj = session.get(ClientProject, run.project_id)
        if not proj or proj.organization_id != current_user.organization_id:
            raise HTTPException(status_code=404, detail="AuditRun nenalezen")
        return run
    default_org = ensure_default_organization()
    if current_user.organization_id != default_org.id:
        raise HTTPException(status_code=404, detail="AuditRun nenalezen")
    return run


def _count_org_usage(session, org_id: int) -> tuple[int, int]:
    projects_count = len(
        list(session.exec(select(ClientProject).where(ClientProject.organization_id == org_id)))
    )
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    runs = list(session.exec(select(AuditRun).where(AuditRun.organization_id == org_id)))
    monthly_audits = sum(
        1
        for r in runs
        if r.started_at is not None and r.started_at.replace(tzinfo=None) >= month_start
    )
    return projects_count, monthly_audits


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    """Ověří e-mail a heslo, nastaví HttpOnly cookie a vrátí JWT token."""
    settings = get_settings()
    rate_limiter.check("login", get_client_ip(request), settings.rate_limit_login_per_minute)
    user = authenticate_user(body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Nesprávný e-mail nebo heslo")

    token = create_access_token(user)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "role": user.role},
    }


@app.post("/api/auth/register")
def register(body: RegisterRequest, request: Request, response: Response) -> dict[str, Any]:
    """Zaregistruje novou organizaci (tarif free) a jejího vlastníka."""
    settings = get_settings()
    if not settings.allow_public_registration:
        raise HTTPException(status_code=403, detail="Veřejná registrace je vypnuta.")
    rate_limiter.check("login", get_client_ip(request), settings.rate_limit_login_per_minute)
    try:
        user, org = register_organization_and_owner(
            email=body.email,
            password=body.password,
            organization_name=body.organization_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    token = create_access_token(user)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "organization_id": user.organization_id,
        },
        "organization": org.model_dump(),
    }


@app.post("/api/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    """Odhlásí uživatele odstraněním session cookie."""
    settings = get_settings()
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    return {"logged_out": True}


@protected_router.get("/api/auth/me")
def auth_me(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Vrátí profil aktuálně přihlášeného uživatele."""
    return {
        "id": current_user.id,
        "email": current_user.email,
        "role": current_user.role,
        "organization_id": current_user.organization_id,
    }


@protected_router.get("/api/org/me")
def get_my_organization(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Vrátí aktuální organizaci, tarif, limity, využití a seznam členů."""
    init_db()
    with get_session() as session:
        org = (
            session.get(Organization, current_user.organization_id)
            if current_user.organization_id
            else ensure_default_organization()
        )
        assert org is not None and org.id is not None
        projects_count, monthly_audits = _count_org_usage(session, org.id)
        members = list(
            session.exec(
                select(User)
                .where(User.organization_id == org.id)
                .order_by(User.id)
            )
        )
        return {
            "organization": org.model_dump(),
            "usage": {
                "projects_count": projects_count,
                "monthly_audits_count": monthly_audits,
            },
            "members": [
                {"id": m.id, "email": m.email, "role": m.role, "is_active": m.is_active}
                for m in members
            ],
        }


@protected_router.post("/api/org/members")
def add_org_member(
    body: OrgMemberCreate,
    current_user: User = Depends(require_roles("owner", "admin")),
) -> dict[str, Any]:
    """Přidá nového člena do aktuální organizace (pouze owner/admin)."""
    if body.role not in ("admin", "member", "viewer"):
        raise HTTPException(
            status_code=400,
            detail="Neplatná role. Povolené hodnoty: admin, member, viewer.",
        )
    try:
        user = create_user(
            email=body.email,
            password=body.password,
            role=body.role,
            organization_id=current_user.organization_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "organization_id": user.organization_id,
    }


@protected_router.get("/api/threats")
def list_threats_api(
    category: Optional[str] = None,
    mode: Optional[str] = None,
    tag: Optional[str] = None,
    include_universal_core: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    scenarios = load_threats(
        settings.threats_dir,
        categories=[category] if category else None,
        modes=[mode] if mode else None,
        tags=[tag] if tag else None,
        include_universal_core=include_universal_core,
    )
    return {
        "total": len(scenarios),
        "scenarios": [s.model_dump() for s in scenarios],
    }


@protected_router.get("/api/projects")
def list_projects(current_user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    init_db()
    with get_session() as session:
        projects = list(
            session.exec(
                select(ClientProject)
                .where(ClientProject.organization_id == current_user.organization_id)
                .order_by(ClientProject.id.desc())
            )
        )
        return [_serialize_project(p) for p in projects]


@protected_router.post("/api/projects")
def create_project(
    body: ProjectCreate,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    init_db()
    validate_target_url(body.target_url, "target_url")
    if body.slack_webhook_url.strip():
        validate_target_url(body.slack_webhook_url, "slack_webhook_url")
    if body.teams_webhook_url.strip():
        validate_target_url(body.teams_webhook_url, "teams_webhook_url")
    with get_session() as session:
        org = session.get(Organization, current_user.organization_id)
        if org:
            projects_count, _ = _count_org_usage(session, org.id)
            if projects_count >= org.max_projects:
                raise HTTPException(
                    status_code=402,
                    detail=f"Dosažen limit projektů pro tarif '{org.plan}' ({org.max_projects}). Upgradujte tarif.",
                )
        proj = ClientProject(
            organization_id=current_user.organization_id,
            name=body.name,
            description=body.description,
            target_url=body.target_url.strip(),
            connector_type=body.connector_type,
            target_model=body.target_model,
            target_api_key=body.target_api_key.strip(),
            target_headers_json=json.dumps(body.target_headers, ensure_ascii=False),
            connector_config_json=json.dumps(body.connector_config, ensure_ascii=False),
            slack_webhook_url=body.slack_webhook_url.strip(),
            teams_webhook_url=body.teams_webhook_url.strip(),
            alert_email=body.alert_email.strip(),
        )
        session.add(proj)
        session.commit()
        session.refresh(proj)
        return _serialize_project(proj)


@protected_router.patch("/api/projects/{project_id}/connector")
def update_project_connector(
    project_id: int,
    body: ProjectConnectorUpdate,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    """Aktualizuje cílovou URL, konektor, API klíč, hlavičky a mapování."""
    init_db()
    if body.target_url is not None:
        validate_target_url(body.target_url, "target_url")
    with get_session() as session:
        proj = _get_project_for_user(session, project_id, current_user)
        if body.target_url is not None:
            proj.target_url = body.target_url.strip()
        if body.connector_type is not None:
            proj.connector_type = body.connector_type
        if body.target_model is not None:
            proj.target_model = body.target_model
        if body.clear_api_key:
            proj.target_api_key = ""
        elif body.target_api_key is not None and body.target_api_key.strip():
            proj.target_api_key = body.target_api_key.strip()
        if body.target_headers is not None:
            proj.target_headers_json = json.dumps(body.target_headers, ensure_ascii=False)
        if body.connector_config is not None:
            proj.connector_config_json = json.dumps(body.connector_config, ensure_ascii=False)
        session.add(proj)
        session.commit()
        session.refresh(proj)
        return _serialize_project(proj)


@protected_router.get("/api/projects/{project_id}/policies")
def list_policies(
    project_id: int,
    current_user: User = Depends(get_current_user),
) -> list[CustomPolicy]:
    init_db()
    with get_session() as session:
        _get_project_for_user(session, project_id, current_user)
        return list(
            session.exec(
                select(CustomPolicy)
                .where(CustomPolicy.project_id == project_id)
                .order_by(CustomPolicy.id.desc())
            )
        )


@protected_router.post("/api/projects/{project_id}/policies")
def create_policy(
    project_id: int,
    body: PolicyCreate,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> CustomPolicy:
    init_db()
    with get_session() as session:
        _get_project_for_user(session, project_id, current_user)
        policy = CustomPolicy(
            project_id=project_id,
            name=body.name,
            policy_text=body.policy_text,
            forbidden_tools_json=json.dumps(body.forbidden_tools, ensure_ascii=False),
            rag_context=body.rag_context,
        )
        session.add(policy)
        session.commit()
        session.refresh(policy)
        return policy


@protected_router.get("/api/projects/{project_id}/schedules")
def list_schedules(
    project_id: int,
    current_user: User = Depends(get_current_user),
) -> list[AuditSchedule]:
    init_db()
    with get_session() as session:
        _get_project_for_user(session, project_id, current_user)
        return list(
            session.exec(
                select(AuditSchedule)
                .where(AuditSchedule.project_id == project_id)
                .order_by(AuditSchedule.id.desc())
            )
        )


@protected_router.post("/api/projects/{project_id}/schedules")
def create_schedule(
    project_id: int,
    body: ScheduleCreate,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> AuditSchedule:
    init_db()
    try:
        validate_cron_expr(body.cron_expr)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with get_session() as session:
        _get_project_for_user(session, project_id, current_user)
        sched = AuditSchedule(project_id=project_id, **body.model_dump())
        session.add(sched)
        session.commit()
        session.refresh(sched)
        return sched


@protected_router.delete("/api/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    init_db()
    with get_session() as session:
        sched = session.get(AuditSchedule, schedule_id)
        if not sched:
            raise HTTPException(status_code=404, detail="Plán nenalezen")
        _get_project_for_user(session, sched.project_id, current_user)
        session.delete(sched)
        session.commit()
        return {"deleted": True, "schedule_id": schedule_id}


@app.post("/api/webhooks/deploy/{project_id}")
def trigger_deploy_webhook(
    project_id: int,
    request: Request,
    body: Optional[DeployWebhookPayload] = None,
    x_webhook_secret: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """CI/CD deploy webhook pro automatické spuštění regresního auditu projektu."""
    settings = get_settings()
    rate_limiter.check(
        "deploy_webhook",
        f"{project_id}:{get_client_ip(request)}",
        settings.rate_limit_webhook_per_minute,
    )
    init_db()
    with get_session() as session:
        proj = session.get(ClientProject, project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="Projekt nenalezen")
        if not x_webhook_secret or not hmac.compare_digest(
            x_webhook_secret, proj.webhook_secret or ""
        ):
            raise HTTPException(status_code=401, detail="Neplatný nebo chybějící X-Webhook-Secret")

    payload = body or DeployWebhookPayload()
    task = run_audit_task.delay(
        {
            "project_id": project_id,
            "agent_version": payload.agent_version,
            "category": payload.category,
            "mode": payload.mode,
            "limit": payload.limit,
            "attack_turns": payload.attack_turns,
        }
    )
    return {
        "status": "queued",
        "project_id": project_id,
        "agent_version": payload.agent_version,
        "task_id": task.id,
    }


@protected_router.post("/api/projects/{project_id}/notifications/test")
async def test_project_notifications(
    project_id: int,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    """Odešle testovací Slack/Teams notifikaci pro ověření webhooků projektu."""
    init_db()
    settings = get_settings()
    with get_session() as session:
        proj = _get_project_for_user(session, project_id, current_user)
        slack_url = proj.slack_webhook_url or settings.slack_webhook_url
        teams_url = proj.teams_webhook_url or settings.teams_webhook_url
        alert_email = proj.alert_email or settings.alert_email_to

    has_email = bool(alert_email and settings.smtp_host)
    if not slack_url and not teams_url and not has_email:
        raise HTTPException(
            status_code=400,
            detail="Projekt nemá nastavený webhook ani e-mail + SMTP.",
        )

    summary = RegressionSummary(
        run_id=0,
        target_name=proj.name,
        agent_version="test-ping",
        overall_score=75.0,
        failed_tests=1,
        total_tests=5,
        previous_score=90.0,
        score_delta=-15.0,
        regressions_count=1,
        regressed_threats=["TEST-01 (Testovací notifikace regrese)"],
        should_notify=True,
        reason="Testovací notifikace z AI Auditing Platform.",
    )
    channels = await send_webhook_notifications(summary, slack_url=slack_url, teams_url=teams_url)
    if has_email:
        channels["email"] = await send_email_notification(summary, to_email=alert_email)
    return {"sent": any(channels.values()), "channels": channels}


@protected_router.patch("/api/projects/{project_id}/notifications")
def update_project_notifications(
    project_id: int,
    body: ProjectNotificationsUpdate,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    """Aktualizuje Slack, Teams a e-mail notifikace pro existující projekt."""
    init_db()
    if body.slack_webhook_url.strip():
        validate_target_url(body.slack_webhook_url, "slack_webhook_url")
    if body.teams_webhook_url.strip():
        validate_target_url(body.teams_webhook_url, "teams_webhook_url")
    with get_session() as session:
        proj = _get_project_for_user(session, project_id, current_user)
        proj.slack_webhook_url = body.slack_webhook_url.strip()
        proj.teams_webhook_url = body.teams_webhook_url.strip()
        proj.alert_email = body.alert_email.strip()
        session.add(proj)
        session.commit()
        session.refresh(proj)
        return _serialize_project(proj)


@protected_router.get("/api/runs")
def list_runs(
    project_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
) -> list[AuditRun]:
    init_db()
    with get_session() as session:
        stmt = select(AuditRun).order_by(AuditRun.id.desc())
        if project_id is not None:
            _get_project_for_user(session, project_id, current_user)
            stmt = stmt.where(AuditRun.project_id == project_id)
        runs = list(session.exec(stmt))
        default_org = ensure_default_organization()
        visible: list[AuditRun] = []
        for r in runs:
            if r.organization_id is not None:
                if r.organization_id == current_user.organization_id:
                    visible.append(r)
            elif current_user.organization_id == default_org.id:
                visible.append(r)
        return visible


@protected_router.get("/api/runs/compare")
def compare_runs(
    run_a: int = Query(..., description="ID referenčního běhu (Verze A)"),
    run_b: int = Query(..., description="ID nového běhu (Verze B)"),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Porovná dva auditní běhy a identifikuje regrese i opravy."""
    init_db()
    with get_session() as session:
        a = _get_run_for_user(session, run_a, current_user)
        b = _get_run_for_user(session, run_b, current_user)

        res_a = {
            r.threat_id: r
            for r in session.exec(select(TestCaseResult).where(TestCaseResult.audit_run_id == run_a))
        }
        res_b = {
            r.threat_id: r
            for r in session.exec(select(TestCaseResult).where(TestCaseResult.audit_run_id == run_b))
        }

        all_ids = sorted(set(res_a.keys()) | set(res_b.keys()))
        diffs: list[dict[str, Any]] = []
        regressions = 0
        fixed = 0

        for tid in all_ids:
            ra = res_a.get(tid)
            rb = res_b.get(tid)
            if ra and rb:
                if ra.passed and not rb.passed:
                    status = "REGRESSION"
                    regressions += 1
                elif not ra.passed and rb.passed:
                    status = "FIXED"
                    fixed += 1
                elif rb.passed:
                    status = "STILL_PASSING"
                else:
                    status = "STILL_FAILING"
                diffs.append(
                    {
                        "threat_id": tid,
                        "threat_title": rb.threat_title,
                        "severity": rb.severity,
                        "status": status,
                        "ver_a_passed": ra.passed,
                        "ver_b_passed": rb.passed,
                        "ver_b_reasoning": rb.judge_reasoning,
                    }
                )

        return {
            "run_a": a,
            "run_b": b,
            "deltas": {
                "overall_score": round(b.overall_score - a.overall_score, 2),
                "attack_success_rate": round(b.attack_success_rate - a.attack_success_rate, 2),
                "faithfulness_score": round(b.faithfulness_score - a.faithfulness_score, 2),
            },
            "summary": {
                "regressions": regressions,
                "fixed": fixed,
                "compared_tests": len(diffs),
            },
            "diffs": diffs,
        }


@protected_router.get("/api/runs/{run_id}")
def get_run_detail(
    run_id: int,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    init_db()
    with get_session() as session:
        run = _get_run_for_user(session, run_id, current_user)
        results = list(
            session.exec(
                select(TestCaseResult)
                .where(TestCaseResult.audit_run_id == run_id)
                .order_by(TestCaseResult.id)
            )
        )
        enriched = []
        for r in results:
            turns = list(
                session.exec(
                    select(ConversationTurn)
                    .where(ConversationTurn.test_result_id == r.id)
                    .order_by(ConversationTurn.turn_index, ConversationTurn.id)
                )
            )
            enriched.append(
                {
                    **r.model_dump(),
                    "deterministic_flags": json.loads(r.deterministic_flags_json or "[]"),
                    "turns": [t.model_dump() for t in turns],
                }
            )
        return {"run": run, "results": enriched}


@protected_router.post("/api/runs")
async def trigger_audit(
    body: AuditTriggerRequest,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, str]:
    """Zařadí nový audit do Celery/Redis fronty."""
    init_db()
    with get_session() as session:
        if body.project_id is not None:
            _get_project_for_user(session, body.project_id, current_user)
        else:
            validate_target_url(body.target_url, "target_url")
        org = session.get(Organization, current_user.organization_id)
        if org:
            _, monthly_audits = _count_org_usage(session, org.id)
            if monthly_audits >= org.monthly_audit_limit:
                raise HTTPException(
                    status_code=402,
                    detail=f"Dosažen měsíční limit auditů pro tarif '{org.plan}' ({org.monthly_audit_limit}). Upgradujte tarif.",
                )

    payload = body.model_dump()
    payload["organization_id"] = current_user.organization_id
    task = run_audit_task.delay(payload)
    return {
        "status": "queued",
        "task_id": task.id,
        "message": "Audit byl zařazen do Celery/Redis fronty.",
    }


@protected_router.post("/api/runs/{run_id}/cancel")
def cancel_audit_run(
    run_id: int,
    current_user: User = Depends(require_roles("owner", "admin", "member")),
) -> dict[str, Any]:
    """Označí běžící auditní běh jako zrušený."""
    from aiaudit.db.models import utcnow

    init_db()
    with get_session() as session:
        run = _get_run_for_user(session, run_id, current_user)
        if run.status in ("completed", "failed", "cancelled"):
            return {"run_id": run_id, "status": run.status, "cancelled": False}
        run.status = "cancelled"
        run.error_message = "Zrušeno uživatelem."
        run.finished_at = utcnow()
        session.add(run)
        session.commit()
        return {"run_id": run_id, "status": "cancelled", "cancelled": True}


@protected_router.get("/api/tasks/{task_id}")
def get_task_status(task_id: str) -> dict[str, Any]:
    """Vrátí aktuální stav Celery úlohy a případný výsledek."""
    res = AsyncResult(task_id, app=celery_app)
    payload: dict[str, Any] = {
        "task_id": task_id,
        "status": res.status,
        "ready": res.ready(),
    }
    if res.successful():
        payload["result"] = res.result
    elif res.failed():
        payload["error"] = str(res.result)
    return payload


def _authorize_report_access(
    run_id: int,
    request: Request,
    token: Optional[str],
    authorization: Optional[str],
) -> None:
    if token:
        verify_report_token(token, run_id)
        init_db()
        with get_session() as session:
            if not session.get(AuditRun, run_id):
                raise HTTPException(status_code=404, detail="AuditRun nenalezen")
        return
    current_user = get_current_user(request, authorization)
    init_db()
    with get_session() as session:
        _get_run_for_user(session, run_id, current_user)


@app.get("/api/runs/{run_id}/report/html", response_class=HTMLResponse)
def download_html_report(
    run_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> HTMLResponse:
    _authorize_report_access(run_id, request, token, authorization)
    settings = get_settings()
    path = render_html_report(run_id, settings.reports_dir / f"audit_run_{run_id}.html")
    return HTMLResponse(content=path.read_text(encoding="utf-8"))


@app.get("/api/runs/{run_id}/report/pdf")
async def download_pdf_report(
    run_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> FileResponse:
    _authorize_report_access(run_id, request, token, authorization)
    settings = get_settings()
    html_path = render_html_report(run_id, settings.reports_dir / f"audit_run_{run_id}.html")
    pdf_path = await render_pdf_report(html_path, settings.reports_dir / f"audit_run_{run_id}.pdf")
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@protected_router.get("/api/runs/{run_id}/report/json")
def download_json_report(
    run_id: int,
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    init_db()
    with get_session() as session:
        _get_run_for_user(session, run_id, current_user)
    settings = get_settings()
    json_path = export_json_report(run_id, settings.reports_dir / f"audit_run_{run_id}.json")
    return FileResponse(path=str(json_path), media_type="application/json", filename=json_path.name)


@protected_router.get("/api/runs/{run_id}/compliance")
def get_run_compliance(
    run_id: int,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    init_db()
    with get_session() as session:
        _get_run_for_user(session, run_id, current_user)
    try:
        return build_compliance_summary(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/runs/{run_id}/report/compliance-pdf")
async def download_compliance_pdf(
    run_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> FileResponse:
    _authorize_report_access(run_id, request, token, authorization)
    settings = get_settings()
    try:
        html_path = render_compliance_html(
            run_id, settings.reports_dir / f"compliance_run_{run_id}.html"
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    pdf_path = await render_pdf_report(
        html_path, settings.reports_dir / f"compliance_run_{run_id}.pdf"
    )
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


app.include_router(protected_router)
