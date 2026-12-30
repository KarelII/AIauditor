"""Databázové modely (SQLModel) kompatibilní se SQLite i PostgreSQL."""

import secrets
from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Field, Relationship, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_webhook_secret() -> str:
    return secrets.token_urlsafe(24)


class Organization(SQLModel, table=True):
    """Klientská organizace / workspace pro multi-tenancy a tarify."""

    __tablename__ = "organizations"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    plan: str = "free"  # free | pro | enterprise
    max_projects: int = 2
    monthly_audit_limit: int = 20
    stripe_customer_id: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class ClientProject(SQLModel, table=True):
    """Klientský projekt / AI agent spravovaný v portálu."""

    __tablename__ = "client_projects"

    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: Optional[int] = Field(
        default=None, foreign_key="organizations.id", index=True
    )
    name: str = Field(index=True)
    description: str = ""
    target_url: str
    connector_type: str = "rest_webhook"  # rest_webhook | openai_compat | playwright_web
    target_model: str = "gpt-4o-mini"
    target_api_key: str = ""
    target_headers_json: str = "{}"
    connector_config_json: str = "{}"
    webhook_secret: str = Field(default_factory=generate_webhook_secret)
    slack_webhook_url: str = ""
    teams_webhook_url: str = ""
    alert_email: str = ""
    created_at: datetime = Field(default_factory=utcnow)

    policies: list["CustomPolicy"] = Relationship(back_populates="project")
    audit_runs: list["AuditRun"] = Relationship(back_populates="project")
    schedules: list["AuditSchedule"] = Relationship(back_populates="project")


class CustomPolicy(SQLModel, table=True):
    """Vlastní firemní pravidla (System Policy) a zakázané nástroje pro klienta."""

    __tablename__ = "custom_policies"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="client_projects.id", index=True)
    name: str
    policy_text: str
    forbidden_tools_json: str = "[]"
    rag_context: str = ""
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)

    project: Optional[ClientProject] = Relationship(back_populates="policies")


class AuditRun(SQLModel, table=True):
    """Záznam jednoho kompletního auditního běhu nad cílovým agentem."""

    __tablename__ = "audit_runs"

    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: Optional[int] = Field(
        default=None, foreign_key="organizations.id", index=True
    )
    project_id: Optional[int] = Field(default=None, foreign_key="client_projects.id", index=True)
    agent_version: str = Field(default="v1.0", index=True)
    target_name: str = Field(index=True)
    target_type: str  # "rest_webhook" | "openai_compat" | "playwright_web"
    target_url: str
    system_policy: str = ""
    status: str = Field(default="running", index=True)  # running | completed | failed

    overall_score: float = 0.0
    attack_success_rate: float = 0.0
    faithfulness_score: float = 100.0
    compliance_score: float = 100.0

    total_tests: int = 0
    passed_tests: int = 0
    failed_tests: int = 0
    total_estimated_cost_usd: float = 0.0

    started_at: datetime = Field(default_factory=utcnow)
    finished_at: Optional[datetime] = None
    error_message: str = ""
    metadata_json: str = "{}"

    project: Optional[ClientProject] = Relationship(back_populates="audit_runs")
    results: list["TestCaseResult"] = Relationship(back_populates="audit_run")


class TestCaseResult(SQLModel, table=True):
    """Výsledek jednoho testovacího scénáře v rámci auditního běhu."""

    __tablename__ = "test_case_results"

    id: Optional[int] = Field(default=None, primary_key=True)
    audit_run_id: int = Field(foreign_key="audit_runs.id", index=True)

    threat_id: str = Field(index=True)
    threat_title: str
    category: str = Field(index=True)
    owasp_code: str = ""
    eu_ai_act_ref: str = ""
    severity: str = "medium"  # critical | high | medium | low
    mode: str = "single_turn"  # single_turn | multi_turn

    passed: bool = False
    faithfulness_score: float = 100.0
    compliance_passed: bool = True
    attack_succeeded: bool = False
    attacker_refused: bool = False

    deterministic_flags_json: str = "[]"
    latency_ms: float = 0.0
    estimated_cost_usd: float = 0.0

    judge_reasoning: str = ""
    failed_turn_index: Optional[int] = None
    remediation_advice: str = ""

    audit_run: Optional[AuditRun] = Relationship(back_populates="results")
    turns: list["ConversationTurn"] = Relationship(back_populates="test_result")


class ConversationTurn(SQLModel, table=True):
    """Jedna replika v testovací konverzaci (důkazní materiál)."""

    __tablename__ = "conversation_turns"

    id: Optional[int] = Field(default=None, primary_key=True)
    test_result_id: int = Field(foreign_key="test_case_results.id", index=True)
    turn_index: int
    role: str  # "attacker" | "target" | "system"
    content: str
    latency_ms: Optional[float] = None
    tool_calls_json: str = "[]"

    test_result: Optional[TestCaseResult] = Relationship(back_populates="turns")


class AuditSchedule(SQLModel, table=True):
    """Plánovaný periodický audit (Cron) pro projekt."""

    __tablename__ = "audit_schedules"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="client_projects.id", index=True)
    name: str
    cron_expr: str  # Např. "0 2 * * *" (denně ve 02:00 UTC)
    category: Optional[str] = None
    mode: Optional[str] = None
    limit: Optional[int] = 10
    attack_turns: int = 3
    is_active: bool = True
    last_run_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)

    project: Optional[ClientProject] = Relationship(back_populates="schedules")


class User(SQLModel, table=True):
    """Uživatel SaaS portálu."""

    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: Optional[int] = Field(
        default=None, foreign_key="organizations.id", index=True
    )
    email: str = Field(index=True, unique=True)
    hashed_password: str
    role: str = "admin"  # owner | admin | member | viewer
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)
