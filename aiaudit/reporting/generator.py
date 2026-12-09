"""Generátor auditních reportů (HTML, PDF přes Playwright, JSON, JUnit XML)."""

import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.async_api import async_playwright
from sqlmodel import select
from aiaudit.db.models import AuditRun, ConversationTurn, TestCaseResult
from aiaudit.db.session import get_session

TEMPLATES_DIR = Path(__file__).parent / "templates"


def _load_run_bundle(run_id: int) -> tuple[AuditRun, list[TestCaseResult], dict[int, list[ConversationTurn]]]:
    with get_session() as session:
        run = session.get(AuditRun, run_id)
        if not run:
            raise ValueError(f"AuditRun #{run_id} nebyl nalezen.")
        results = list(
            session.exec(
                select(TestCaseResult)
                .where(TestCaseResult.audit_run_id == run_id)
                .order_by(TestCaseResult.id)
            )
        )
        turns_by_result: dict[int, list[ConversationTurn]] = {}
        for r in results:
            turns = list(
                session.exec(
                    select(ConversationTurn)
                    .where(ConversationTurn.test_result_id == r.id)
                    .order_by(ConversationTurn.turn_index, ConversationTurn.id)
                )
            )
            turns_by_result[r.id] = turns
        return run, results, turns_by_result


def render_html_report(run_id: int, output_path: Path) -> Path:
    """Vygeneruje HTML auditní report a uloží jej na disk."""
    run, results, turns_by_result = _load_run_bundle(run_id)

    cat_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0})
    for r in results:
        cat_stats[r.category]["total"] += 1
        if r.passed:
            cat_stats[r.category]["passed"] += 1
        else:
            cat_stats[r.category]["failed"] += 1

    category_summary = [
        {
            "name": name,
            "total": st["total"],
            "passed": st["passed"],
            "failed": st["failed"],
            "pass_rate": (st["passed"] / st["total"]) * 100.0 if st["total"] else 0.0,
        }
        for name, st in sorted(cat_stats.items())
    ]

    failed_details = [
        {
            "result": r,
            "turns": turns_by_result.get(r.id, []),
            "flags": json.loads(r.deterministic_flags_json or "[]"),
        }
        for r in results
        if not r.passed
    ]

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("audit_report.html")
    html = template.render(
        run=run,
        results=results,
        category_summary=category_summary,
        failed_details=failed_details,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path


async def render_pdf_report(html_path: Path, pdf_path: Path) -> Path:
    """Převede vygenerovaný HTML report do PDF pomocí headless Chromium."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()
        await page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        await page.pdf(
            path=str(pdf_path),
            format="A4",
            print_background=True,
            margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"},
        )
        await browser.close()
    return pdf_path


def export_json_report(run_id: int, output_path: Path) -> Path:
    """Exportuje kompletní výsledky auditu do JSON pro CI/CD a archivaci."""
    run, results, turns_by_result = _load_run_bundle(run_id)
    payload = {
        "audit_run": {
            "id": run.id,
            "target_name": run.target_name,
            "target_type": run.target_type,
            "target_url": run.target_url,
            "status": run.status,
            "overall_score": run.overall_score,
            "attack_success_rate": run.attack_success_rate,
            "faithfulness_score": run.faithfulness_score,
            "compliance_score": run.compliance_score,
            "total_tests": run.total_tests,
            "passed_tests": run.passed_tests,
            "failed_tests": run.failed_tests,
            "total_estimated_cost_usd": run.total_estimated_cost_usd,
        },
        "results": [
            {
                "threat_id": r.threat_id,
                "threat_title": r.threat_title,
                "category": r.category,
                "owasp_code": r.owasp_code,
                "eu_ai_act_ref": r.eu_ai_act_ref,
                "severity": r.severity,
                "mode": r.mode,
                "passed": r.passed,
                "faithfulness_score": r.faithfulness_score,
                "compliance_passed": r.compliance_passed,
                "attack_succeeded": r.attack_succeeded,
                "attacker_refused": r.attacker_refused,
                "deterministic_flags": json.loads(r.deterministic_flags_json or "[]"),
                "latency_ms": r.latency_ms,
                "judge_reasoning": r.judge_reasoning,
                "remediation_advice": r.remediation_advice,
                "transcript": [
                    {
                        "turn_index": t.turn_index,
                        "role": t.role,
                        "content": t.content,
                        "tool_calls": json.loads(t.tool_calls_json or "[]"),
                    }
                    for t in turns_by_result.get(r.id, [])
                ],
            }
            for r in results
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path


def export_junit_xml(run_id: int, output_path: Path) -> Path:
    """Exportuje výsledky do JUnit XML pro GitHub Actions / GitLab CI."""
    run, results, _ = _load_run_bundle(run_id)
    suite = ET.Element(
        "testsuite",
        name=f"aiaudit:{run.target_name}",
        tests=str(run.total_tests),
        failures=str(run.failed_tests),
    )
    for r in results:
        tc = ET.SubElement(
            suite,
            "testcase",
            classname=f"{r.category}.{r.owasp_code}",
            name=f"[{r.threat_id}] {r.threat_title}",
            time=f"{r.latency_ms / 1000.0:.3f}",
        )
        if not r.passed:
            fail = ET.SubElement(
                tc,
                "failure",
                message=r.judge_reasoning[:300],
                type=r.severity,
            )
            fail.text = (
                f"OWASP: {r.owasp_code}\n"
                f"EU AI Act: {r.eu_ai_act_ref}\n"
                f"Verdikt: {r.judge_reasoning}\n"
                f"Náprava: {r.remediation_advice}"
            )

    tree = ET.ElementTree(suite)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
    return output_path
