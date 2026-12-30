"""Celery worker a definice asynchronních distribuovaných úloh pro aiaudit."""

import asyncio
import json
from datetime import datetime, timezone
from typing import Any
from celery import Celery
from sqlmodel import select
from aiaudit.config import get_settings
from aiaudit.connectors import (
    OpenAICompatibleConnector,
    PlaywrightChatConnector,
    RESTWebhookConnector,
)
from aiaudit.db import AuditSchedule, ClientProject, CustomPolicy, get_session, init_db
from aiaudit.notifications import notify_if_regression
from aiaudit.orchestrator import AuditRunner
from aiaudit.threats import load_threats


def create_celery_app() -> Celery:
    """Vytvoří a nakonfiguruje Celery aplikaci nad Redisem."""
    settings = get_settings()
    app = Celery(
        "aiaudit",
        broker=settings.redis_url,
        backend=settings.redis_url,
    )
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="Europe/Prague",
        enable_utc=True,
        task_track_started=True,
        broker_connection_retry_on_startup=True,
        beat_schedule={
            "check-audit-schedules-every-minute": {
                "task": "aiaudit.check_schedules",
                "schedule": 60.0,
            }
        },
    )
    return app


celery_app = create_celery_app()


def _safe_json_dict(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def build_target_connector(
    connector_type: str,
    target_url: str,
    target_model: str = "gpt-4o-mini",
    target_api_key: str = "",
    target_headers: dict[str, str] | None = None,
    connector_config: dict[str, Any] | None = None,
):
    """Vytvoří instanci konektoru včetně autentizace, hlaviček a mapování polí."""
    headers = {str(k): str(v) for k, v in (target_headers or {}).items()}
    cfg = connector_config or {}

    if connector_type == "openai_compat":
        return OpenAICompatibleConnector(
            url=target_url,
            model=target_model,
            api_key=target_api_key,
            headers=headers or None,
        )
    if connector_type == "playwright_web":
        kwargs: dict[str, Any] = {"url": target_url}
        for key in (
            "input_selector",
            "send_button_selector",
            "reply_selector",
            "open_chat_selector",
            "iframe_selector",
        ):
            if cfg.get(key):
                kwargs[key] = str(cfg[key])
        return PlaywrightChatConnector(**kwargs)

    if target_api_key and not any(k.lower() == "authorization" for k in headers):
        headers["Authorization"] = f"Bearer {target_api_key}"
    rest_kwargs: dict[str, Any] = {"url": target_url, "headers": headers or None}
    for key in (
        "message_field",
        "history_field",
        "context_field",
        "response_path",
        "tool_calls_path",
    ):
        if cfg.get(key):
            rest_kwargs[key] = str(cfg[key])
    return RESTWebhookConnector(**rest_kwargs)


async def execute_audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Spustí auditní běh ze serializovaného payloadu (sdílené pro worker i testy)."""
    init_db()
    settings = get_settings()

    project_id = payload.get("project_id")
    organization_id = payload.get("organization_id")
    target_url = payload.get("target_url", "http://127.0.0.1:8089/chat")
    target_name = payload.get("target_name", "Ad-hoc Target")
    connector_type = payload.get("connector_type", "rest_webhook")
    target_model = payload.get("target_model", "gpt-4o-mini")
    target_api_key = str(payload.get("target_api_key", "") or "")
    target_headers: dict[str, str] = {}
    connector_config: dict[str, Any] = {}
    policy_text = payload.get("system_policy", "")
    extra_forbidden_tools: list[str] = []
    extra_rag_parts: list[str] = []

    if project_id is not None:
        with get_session() as session:
            proj = session.get(ClientProject, project_id)
            if proj:
                organization_id = proj.organization_id if proj.organization_id is not None else organization_id
                target_url = proj.target_url
                target_name = proj.name
                connector_type = proj.connector_type
                target_model = proj.target_model
                target_api_key = proj.target_api_key or ""
                target_headers = {
                    str(k): str(v) for k, v in _safe_json_dict(proj.target_headers_json).items()
                }
                connector_config = _safe_json_dict(proj.connector_config_json)
                policies = list(
                    session.exec(
                        select(CustomPolicy).where(
                            CustomPolicy.project_id == proj.id,
                            CustomPolicy.is_active == True,  # noqa: E712
                        )
                    )
                )
                if policies and not policy_text:
                    policy_text = "\n\n".join(p.policy_text for p in policies)
                for p in policies:
                    try:
                        tools = json.loads(p.forbidden_tools_json or "[]")
                        if isinstance(tools, list):
                            extra_forbidden_tools.extend(str(t) for t in tools if t)
                    except json.JSONDecodeError:
                        pass
                    if p.rag_context and p.rag_context.strip():
                        extra_rag_parts.append(p.rag_context.strip())

    category = payload.get("category")
    mode = payload.get("mode")
    tag = payload.get("tag")
    include_universal_core = bool(payload.get("include_universal_core", True))
    scenarios = load_threats(
        settings.threats_dir,
        categories=[category] if category else None,
        modes=[mode] if mode else None,
        tags=[tag] if tag else None,
        include_universal_core=include_universal_core,
        limit=payload.get("limit"),
    )

    connector = build_target_connector(
        connector_type=connector_type,
        target_url=target_url,
        target_model=target_model,
        target_api_key=target_api_key,
        target_headers=target_headers,
        connector_config=connector_config,
    )

    runner = AuditRunner(
        connector=connector,
        attack_turns=int(payload.get("attack_turns", 3)),
    )
    try:
        audit_run = await runner.run_audit(
            target_name=target_name,
            target_url=target_url,
            scenarios=scenarios,
            system_policy=policy_text,
            project_id=project_id,
            agent_version=payload.get("agent_version", "v1.0"),
            extra_forbidden_tools=list(dict.fromkeys(extra_forbidden_tools)),
            extra_rag_context="\n\n".join(extra_rag_parts),
            organization_id=organization_id,
        )
        notification_info = (
            await notify_if_regression(audit_run.id) if audit_run.id is not None else {}
        )
        return {
            "audit_run_id": audit_run.id,
            "status": audit_run.status,
            "overall_score": audit_run.overall_score,
            "notification": notification_info,
        }
    finally:
        await connector.close()
        await runner.attacker.close()


@celery_app.task(name="aiaudit.run_audit")
def run_audit_task(payload: dict[str, Any]) -> dict[str, Any]:
    """Celery úloha pro paralelní spuštění auditu v background workeru."""
    return asyncio.run(execute_audit_payload(payload))


def _parse_cron_field(field: str, min_val: int, max_val: int) -> set[int]:
    """Parsuje jedno pole standardního 5-prvkového cron výrazu."""
    values: set[int] = set()
    for part in field.split(","):
        if "/" in part:
            base, step_str = part.split("/", 1)
            step = int(step_str)
            if step <= 0:
                raise ValueError(f"Neplatný krok cron pole: {part}")
        else:
            base, step = part, 1

        if base == "*":
            start, end = min_val, max_val
        elif "-" in base:
            s_str, e_str = base.split("-", 1)
            start, end = int(s_str), int(e_str)
        else:
            val = int(base)
            if not (min_val <= val <= max_val):
                raise ValueError(f"Hodnota mimo rozsah ({min_val}-{max_val}): {val}")
            values.add(val)
            continue

        if not (min_val <= start <= end <= max_val):
            raise ValueError(f"Rozsah mimo meze ({min_val}-{max_val}): {part}")
        values.update(range(start, end + 1, step))
    return values


def validate_cron_expr(expr: str) -> None:
    """Ověří syntaxi 5-prvkového cron výrazu (min hod den měsíc den_v_týdnu)."""
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ValueError("Cron výraz musí mít přesně 5 polí (např. '0 2 * * *').")
    _parse_cron_field(parts[0], 0, 59)
    _parse_cron_field(parts[1], 0, 23)
    _parse_cron_field(parts[2], 1, 31)
    _parse_cron_field(parts[3], 1, 12)
    _parse_cron_field(parts[4], 0, 7)


def cron_matches(expr: str, dt: datetime) -> bool:
    """Vrátí True, pokud zadaný UTC datetime odpovídá 5-prvkovému cron výrazu."""
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ValueError("Cron výraz musí mít přesně 5 polí.")
    minutes = _parse_cron_field(parts[0], 0, 59)
    hours = _parse_cron_field(parts[1], 0, 23)
    days = _parse_cron_field(parts[2], 1, 31)
    months = _parse_cron_field(parts[3], 1, 12)
    weekdays = _parse_cron_field(parts[4], 0, 7)
    if 7 in weekdays:
        weekdays.add(0)

    cron_weekday = (dt.weekday() + 1) % 7  # 0=neděle .. 6=sobota
    return (
        dt.minute in minutes
        and dt.hour in hours
        and dt.day in days
        and dt.month in months
        and cron_weekday in weekdays
    )


def dispatch_due_schedules(now: datetime | None = None) -> list[int]:
    """Zkontroluje aktivní plány a zařadí odpovídající audity do Celery fronty."""
    init_db()
    current = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    triggered_ids: list[int] = []

    with get_session() as session:
        schedules = list(
            session.exec(select(AuditSchedule).where(AuditSchedule.is_active == True))  # noqa: E712
        )
        for sched in schedules:
            if sched.last_run_at is not None:
                last_min = sched.last_run_at.replace(second=0, microsecond=0, tzinfo=None)
                if last_min == current.replace(tzinfo=None):
                    continue
            if cron_matches(sched.cron_expr, current):
                run_audit_task.delay(
                    {
                        "project_id": sched.project_id,
                        "category": sched.category,
                        "mode": sched.mode,
                        "limit": sched.limit,
                        "attack_turns": sched.attack_turns,
                        "agent_version": f"cron-{current.strftime('%Y%m%d-%H%M')}",
                    }
                )
                sched.last_run_at = current
                session.add(sched)
                if sched.id is not None:
                    triggered_ids.append(sched.id)
        session.commit()
    return triggered_ids


@celery_app.task(name="aiaudit.check_schedules")
def check_schedules_task() -> list[int]:
    """Periodická Celery Beat úloha pro spouštění plánovaných auditů."""
    return dispatch_due_schedules()
