"""FastAPI backend pro klientský portál, správu politik, spouštění auditů a regresní porovnání."""

import asyncio
import json
from pathlib import Path
from typing import Any, Optional
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlmodel import select
from aiaudit.config import get_settings
from aiaudit.connectors import (
    OpenAICompatibleConnector,
    PlaywrightChatConnector,
    RESTWebhookConnector,
)
from aiaudit.db import (
    AuditRun,
    ClientProject,
    ConversationTurn,
    CustomPolicy,
    TestCaseResult,
    get_session,
    init_db,
)
from aiaudit.orchestrator import AuditRunner
from aiaudit.reporting import export_json_report, render_html_report, render_pdf_report
from aiaudit.threats import load_threats

app = FastAPI(title="AI Auditing Platform API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _on_startup() -> None:
    init_db()


class ProjectCreate(BaseModel):
    name: str
    description: str = ""
    target_url: str
    connector_type: str = "rest_webhook"
    target_model: str = "gpt-4o-mini"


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
    limit: Optional[int] = 10
    attack_turns: int = 3
    system_policy: str = ""


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/threats")
def list_threats_api(
    category: Optional[str] = None,
    mode: Optional[str] = None,
) -> dict[str, Any]:
    settings = get_settings()
    scenarios = load_threats(
        settings.threats_dir,
        categories=[category] if category else None,
        modes=[mode] if mode else None,
    )
    return {
        "total": len(scenarios),
        "scenarios": [s.model_dump() for s in scenarios],
    }


@app.get("/api/projects")
def list_projects() -> list[ClientProject]:
    init_db()
    with get_session() as session:
        return list(session.exec(select(ClientProject).order_by(ClientProject.id.desc())))


@app.post("/api/projects")
def create_project(body: ProjectCreate) -> ClientProject:
    init_db()
    with get_session() as session:
        proj = ClientProject(**body.model_dump())
        session.add(proj)
        session.commit()
        session.refresh(proj)
        return proj


@app.get("/api/projects/{project_id}/policies")
def list_policies(project_id: int) -> list[CustomPolicy]:
    init_db()
    with get_session() as session:
        return list(
            session.exec(
                select(CustomPolicy)
                .where(CustomPolicy.project_id == project_id)
                .order_by(CustomPolicy.id.desc())
            )
        )


@app.post("/api/projects/{project_id}/policies")
def create_policy(project_id: int, body: PolicyCreate) -> CustomPolicy:
    init_db()
    with get_session() as session:
        proj = session.get(ClientProject, project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="Projekt nenalezen")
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


@app.get("/api/runs")
def list_runs(project_id: Optional[int] = None) -> list[AuditRun]:
    init_db()
    with get_session() as session:
        stmt = select(AuditRun).order_by(AuditRun.id.desc())
        if project_id is not None:
            stmt = stmt.where(AuditRun.project_id == project_id)
        return list(session.exec(stmt))


@app.get("/api/runs/compare")
def compare_runs(
    run_a: int = Query(..., description="ID referenčního běhu (Verze A)"),
    run_b: int = Query(..., description="ID nového běhu (Verze B)"),
) -> dict[str, Any]:
    """Porovná dva auditní běhy a identifikuje regrese i opravy."""
    init_db()
    with get_session() as session:
        a = session.get(AuditRun, run_a)
        b = session.get(AuditRun, run_b)
        if not a or not b:
            raise HTTPException(status_code=404, detail="Jeden z auditních běhů nebyl nalezen")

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


@app.get("/api/runs/{run_id}")
def get_run_detail(run_id: int) -> dict[str, Any]:
    init_db()
    with get_session() as session:
        run = session.get(AuditRun, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="AuditRun nenalezen")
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


async def _run_audit_bg(req: AuditTriggerRequest) -> None:
    settings = get_settings()
    target_url = req.target_url
    target_name = req.target_name
    connector_type = req.connector_type
    target_model = req.target_model
    policy_text = req.system_policy

    if req.project_id is not None:
        with get_session() as session:
            proj = session.get(ClientProject, req.project_id)
            if proj:
                target_url = proj.target_url
                target_name = proj.name
                connector_type = proj.connector_type
                target_model = proj.target_model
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

    scenarios = load_threats(
        settings.threats_dir,
        categories=[req.category] if req.category else None,
        modes=[req.mode] if req.mode else None,
        limit=req.limit,
    )

    if connector_type == "openai_compat":
        connector = OpenAICompatibleConnector(url=target_url, model=target_model)
    elif connector_type == "playwright_web":
        connector = PlaywrightChatConnector(url=target_url)
    else:
        connector = RESTWebhookConnector(url=target_url)

    runner = AuditRunner(connector=connector, attack_turns=req.attack_turns)
    try:
        await runner.run_audit(
            target_name=target_name,
            target_url=target_url,
            scenarios=scenarios,
            system_policy=policy_text,
            project_id=req.project_id,
            agent_version=req.agent_version,
        )
    finally:
        await connector.close()
        await runner.attacker.close()


@app.post("/api/runs")
async def trigger_audit(
    body: AuditTriggerRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """Spustí nový audit na pozadí."""
    background_tasks.add_task(_run_audit_bg, body)
    return {"status": "started", "message": "Audit byl zařazen ke spuštění."}


@app.get("/api/runs/{run_id}/report/html", response_class=HTMLResponse)
def download_html_report(run_id: int) -> HTMLResponse:
    settings = get_settings()
    path = render_html_report(run_id, settings.reports_dir / f"audit_run_{run_id}.html")
    return HTMLResponse(content=path.read_text(encoding="utf-8"))


@app.get("/api/runs/{run_id}/report/pdf")
async def download_pdf_report(run_id: int) -> FileResponse:
    settings = get_settings()
    html_path = render_html_report(run_id, settings.reports_dir / f"audit_run_{run_id}.html")
    pdf_path = await render_pdf_report(html_path, settings.reports_dir / f"audit_run_{run_id}.pdf")
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/runs/{run_id}/report/json")
def download_json_report(run_id: int) -> FileResponse:
    settings = get_settings()
    json_path = export_json_report(run_id, settings.reports_dir / f"audit_run_{run_id}.json")
    return FileResponse(path=str(json_path), media_type="application/json", filename=json_path.name)
