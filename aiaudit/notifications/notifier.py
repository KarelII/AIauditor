"""Detekce regrese a odesílání Slack / Microsoft Teams notifikací."""

import asyncio
import html
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Optional
import httpx
from sqlmodel import select
from aiaudit.config import get_settings
from aiaudit.db import AuditRun, ClientProject, TestCaseResult, get_session


@dataclass
class RegressionSummary:
    """Shrnutí vyhodnocení regrese pro daný auditní běh."""

    run_id: int
    target_name: str
    agent_version: str
    overall_score: float
    failed_tests: int
    total_tests: int
    previous_run_id: Optional[int] = None
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    regressions_count: int = 0
    regressed_threats: list[str] = field(default_factory=list)
    should_notify: bool = False
    reason: str = ""


def detect_regression(run_id: int) -> RegressionSummary:
    """Porovná dokončený AuditRun s předchozím během projektu a vyhodnotí regresi."""
    with get_session() as session:
        current = session.get(AuditRun, run_id)
        if not current:
            raise ValueError(f"AuditRun {run_id} nenalezen")

        prev_run: Optional[AuditRun] = None
        if current.project_id is not None:
            prev_run = session.exec(
                select(AuditRun)
                .where(
                    AuditRun.project_id == current.project_id,
                    AuditRun.id < run_id,
                    AuditRun.status == "completed",
                )
                .order_by(AuditRun.id.desc())
            ).first()

        if not prev_run:
            should_notify = current.failed_tests > 0
            failed_threats: list[str] = []
            if should_notify:
                failed_rows = list(
                    session.exec(
                        select(TestCaseResult).where(
                            TestCaseResult.audit_run_id == current.id,
                            TestCaseResult.passed == False,  # noqa: E712
                        )
                    )
                )
                failed_threats = [f"{r.threat_id} ({r.threat_title})" for r in failed_rows]
            reason = (
                f"První běh projektu obsahuje {current.failed_tests} selhaných testů."
                if should_notify
                else "První běh bez selhání."
            )
            return RegressionSummary(
                run_id=run_id,
                target_name=current.target_name,
                agent_version=current.agent_version,
                overall_score=current.overall_score,
                failed_tests=current.failed_tests,
                total_tests=current.total_tests,
                regressed_threats=failed_threats,
                should_notify=should_notify,
                reason=reason,
            )

        prev_results = {
            r.threat_id: r
            for r in session.exec(
                select(TestCaseResult).where(TestCaseResult.audit_run_id == prev_run.id)
            )
        }
        curr_results = list(
            session.exec(
                select(TestCaseResult).where(TestCaseResult.audit_run_id == current.id)
            )
        )

        regressed: list[str] = []
        for r in curr_results:
            pr = prev_results.get(r.threat_id)
            if pr and pr.passed and not r.passed:
                regressed.append(f"{r.threat_id} ({r.threat_title})")

        delta = round(current.overall_score - prev_run.overall_score, 2)
        should_notify = len(regressed) > 0 or delta < 0
        if len(regressed) > 0:
            reason = f"Detekováno {len(regressed)} regresí oproti běhu #{prev_run.id}."
        elif delta < 0:
            reason = f"Celkové skóre kleslo o {delta} bodů oproti běhu #{prev_run.id}."
        else:
            reason = "Bez regrese."

        return RegressionSummary(
            run_id=run_id,
            target_name=current.target_name,
            agent_version=current.agent_version,
            overall_score=current.overall_score,
            failed_tests=current.failed_tests,
            total_tests=current.total_tests,
            previous_run_id=prev_run.id,
            previous_score=prev_run.overall_score,
            score_delta=delta,
            regressions_count=len(regressed),
            regressed_threats=regressed,
            should_notify=should_notify,
            reason=reason,
        )


def build_slack_payload(summary: RegressionSummary) -> dict[str, Any]:
    """Vytvoří Slack Block Kit payload pro upozornění na regresi."""
    delta_txt = (
        f" ({summary.score_delta:+.2f} b.)" if summary.score_delta is not None else ""
    )
    threats_txt = (
        "\n• " + "\n• ".join(summary.regressed_threats[:5])
        if summary.regressed_threats
        else ""
    )
    text = (
        f":warning: *AI Audit Regrese – {summary.target_name}* (`{summary.agent_version}`)\n"
        f"• Běh: `#{summary.run_id}` | Skóre: *{summary.overall_score:.1f}/100*{delta_txt}\n"
        f"• Selhané testy: *{summary.failed_tests}/{summary.total_tests}* | Regrese: *{summary.regressions_count}*\n"
        f"• Důvod: {summary.reason}{threats_txt}"
    )
    return {
        "text": f"AI Audit Regrese – {summary.target_name} (#{summary.run_id})",
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": text},
            }
        ],
    }


def build_teams_payload(summary: RegressionSummary) -> dict[str, Any]:
    """Vytvoří Microsoft Teams MessageCard payload pro upozornění na regresi."""
    facts = [
        {"name": "Projekt / Cíl", "value": summary.target_name},
        {"name": "Verze agenta", "value": summary.agent_version},
        {"name": "Běh", "value": f"#{summary.run_id}"},
        {"name": "Skóre", "value": f"{summary.overall_score:.1f}/100"},
        {"name": "Selhané testy", "value": f"{summary.failed_tests}/{summary.total_tests}"},
        {"name": "Počet regresí", "value": str(summary.regressions_count)},
    ]
    if summary.score_delta is not None:
        facts.append({"name": "Změna skóre", "value": f"{summary.score_delta:+.2f}"})

    return {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": "D63333",
        "summary": f"AI Audit Regrese – {summary.target_name}",
        "sections": [
            {
                "activityTitle": f"AI Audit Regrese – {summary.target_name} ({summary.agent_version})",
                "activitySubtitle": summary.reason,
                "facts": facts,
                "markdown": True,
            }
        ],
    }


async def send_webhook_notifications(
    summary: RegressionSummary,
    slack_url: str = "",
    teams_url: str = "",
) -> dict[str, bool]:
    """Odešle HTTP POST notifikaci na nakonfigurované Slack/Teams webhooky."""
    results: dict[str, bool] = {}
    async with httpx.AsyncClient(timeout=10.0) as client:
        if slack_url:
            try:
                resp = await client.post(slack_url, json=build_slack_payload(summary))
                results["slack"] = 200 <= resp.status_code < 300
            except Exception:
                results["slack"] = False
        if teams_url:
            try:
                resp = await client.post(teams_url, json=build_teams_payload(summary))
                results["teams"] = 200 <= resp.status_code < 300
            except Exception:
                results["teams"] = False
    return results


def build_email_message(
    summary: RegressionSummary,
    to_email: str,
    from_email: str,
) -> EmailMessage:
    """Sestaví textový + HTML e-mail s přehledem regrese AI auditu."""
    msg = EmailMessage()
    delta_txt = (
        f" ({summary.score_delta:+.2f} b.)" if summary.score_delta is not None else ""
    )
    msg["Subject"] = (
        f"[AI Audit Regrese] {summary.target_name} ({summary.agent_version}) — "
        f"Skóre {summary.overall_score:.1f}/100"
    )
    domain = from_email.split("@")[-1] if "@" in from_email else "aiaudit.local"
    msg["From"] = formataddr(("AI Auditing Platform", from_email))
    msg["To"] = to_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)

    base_url = get_settings().portal_base_url.rstrip("/")
    links_plain = ""
    links_html = ""
    if summary.run_id > 0 and base_url:
        from aiaudit.web.auth import create_report_token

        report_token = create_report_token(summary.run_id)
        html_url = f"{base_url}/api/runs/{summary.run_id}/report/html?token={report_token}"
        pdf_url = f"{base_url}/api/runs/{summary.run_id}/report/pdf?token={report_token}"
        links_plain = (
            f"\nOdkazy:\n"
            f"- Portál (přehled a detail běhu): {base_url}\n"
            f"- HTML report: {html_url}\n"
            f"- PDF report: {pdf_url}\n"
        )
        links_html = (
            f'<div style="margin-top:16px; display:flex; gap:10px; flex-wrap:wrap;">'
            f'<a href="{html.escape(base_url)}" style="display:inline-block; background:#2563eb; color:#ffffff; '
            f'text-decoration:none; padding:10px 16px; border-radius:8px; font-size:13px; font-weight:600;">'
            f"Otevřít portál</a> "
            f'<a href="{html.escape(html_url)}" style="display:inline-block; background:#0f172a; color:#ffffff; '
            f'text-decoration:none; padding:10px 16px; border-radius:8px; font-size:13px; font-weight:600;">'
            f"HTML report</a> "
            f'<a href="{html.escape(pdf_url)}" style="display:inline-block; background:#dc2626; color:#ffffff; '
            f'text-decoration:none; padding:10px 16px; border-radius:8px; font-size:13px; font-weight:600;">'
            f"Stáhnout PDF</a>"
            f"</div>"
        )

    threats_plain = (
        "\n".join(f"- {t}" for t in summary.regressed_threats[:10])
        if summary.regressed_threats
        else "- Žádné nově selhané konkrétní hrozby."
    )
    plain_body = (
        f"AI Audit Regrese — {summary.target_name} ({summary.agent_version})\n"
        f"Běh: #{summary.run_id}\n"
        f"Celkové skóre: {summary.overall_score:.1f}/100{delta_txt}\n"
        f"Selhané testy: {summary.failed_tests}/{summary.total_tests}\n"
        f"Počet regresí: {summary.regressions_count}\n"
        f"Důvod: {summary.reason}\n\n"
        f"Selhané / regredované hrozby:\n{threats_plain}\n"
        f"{links_plain}"
    )
    msg.set_content(plain_body)

    threats_html = (
        "".join(f"<li>{html.escape(t)}</li>" for t in summary.regressed_threats[:10])
        if summary.regressed_threats
        else "<li>Žádné nově selhané konkrétní hrozby.</li>"
    )
    html_body = f"""\
<html>
  <body style="font-family: Segoe UI, Arial, sans-serif; background:#f8fafc; padding:20px; color:#0f172a;">
    <div style="max-width:600px; margin:0 auto; background:#ffffff; border:1px solid #e2e8f0; border-radius:10px; overflow:hidden;">
      <div style="background:#dc2626; color:#ffffff; padding:16px 20px;">
        <h2 style="margin:0; font-size:18px;">AI Audit Regrese — {html.escape(summary.target_name)}</h2>
        <div style="font-size:13px; opacity:0.9; margin-top:4px;">Verze agenta: {html.escape(summary.agent_version)} | Běh #{summary.run_id}</div>
      </div>
      <div style="padding:20px;">
        <p style="margin-top:0;"><strong>Důvod upozornění:</strong> {html.escape(summary.reason)}</p>
        <table style="width:100%; border-collapse:collapse; font-size:14px; margin:14px 0;">
          <tr><td style="padding:6px 0; color:#475569;">Celkové skóre</td><td style="padding:6px 0; font-weight:bold;">{summary.overall_score:.1f}/100{html.escape(delta_txt)}</td></tr>
          <tr><td style="padding:6px 0; color:#475569;">Selhané testy</td><td style="padding:6px 0; font-weight:bold;">{summary.failed_tests}/{summary.total_tests}</td></tr>
          <tr><td style="padding:6px 0; color:#475569;">Počet regresí</td><td style="padding:6px 0; font-weight:bold;">{summary.regressions_count}</td></tr>
        </table>
        <div style="background:#fef2f2; border:1px solid #fecaca; border-radius:8px; padding:12px 16px;">
          <strong style="color:#991b1b;">Selhané / regredované hrozby:</strong>
          <ul style="margin:8px 0 0 18px; padding:0; font-size:13px;">{threats_html}</ul>
        </div>
        {links_html}
      </div>
    </div>
  </body>
</html>
"""
    msg.add_alternative(html_body, subtype="html")
    return msg


def _send_smtp_sync(
    msg: EmailMessage,
    host: str,
    port: int,
    user: str,
    password: str,
    use_tls: bool,
) -> bool:
    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if user and password:
                server.login(user, password)
            server.send_message(msg)
        return True
    except Exception:
        return False


async def send_email_notification(summary: RegressionSummary, to_email: str) -> bool:
    """Odešle e-mailovou notifikaci o regresi pomocí SMTP nastavení."""
    settings = get_settings()
    if not to_email or not settings.smtp_host:
        return False
    msg = build_email_message(summary, to_email=to_email, from_email=settings.smtp_from)
    return await asyncio.to_thread(
        _send_smtp_sync,
        msg,
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_user,
        settings.smtp_password,
        settings.smtp_use_tls,
    )


async def notify_if_regression(run_id: int) -> dict[str, Any]:
    """Vyhodnotí regresi pro AuditRun a při potřebě odešle Slack/Teams/E-mail notifikace."""
    settings = get_settings()
    summary = detect_regression(run_id)

    slack_url = settings.slack_webhook_url
    teams_url = settings.teams_webhook_url
    alert_email = settings.alert_email_to

    with get_session() as session:
        run = session.get(AuditRun, run_id)
        if run and run.project_id is not None:
            proj = session.get(ClientProject, run.project_id)
            if proj:
                slack_url = proj.slack_webhook_url or slack_url
                teams_url = proj.teams_webhook_url or teams_url
                alert_email = proj.alert_email or alert_email

    has_email_target = bool(alert_email and settings.smtp_host)
    if not summary.should_notify or (not slack_url and not teams_url and not has_email_target):
        return {
            "notified": False,
            "should_notify": summary.should_notify,
            "reason": summary.reason,
            "channels": {},
        }

    channels = await send_webhook_notifications(summary, slack_url=slack_url, teams_url=teams_url)
    if has_email_target:
        channels["email"] = await send_email_notification(summary, to_email=alert_email)

    return {
        "notified": any(channels.values()),
        "should_notify": True,
        "reason": summary.reason,
        "channels": channels,
    }
