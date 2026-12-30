"""CLI rozhraní platformy aiaudit (Typer + Rich)."""

import asyncio
from collections import Counter
from pathlib import Path
from typing import Optional
import typer
import uvicorn
from rich.console import Console
from rich.table import Table
from aiaudit.config import get_settings
from aiaudit.connectors import OpenAICompatibleConnector, RESTWebhookConnector
from aiaudit.orchestrator import AuditRunner
from aiaudit.reporting import (
    export_json_report,
    export_junit_xml,
    render_html_report,
    render_pdf_report,
)
from aiaudit.threats import approve_staged_threats, fetch_and_stage_threats, load_threats

app = typer.Typer(
    name="aiaudit",
    help="Nezávislá AI platforma pro Red-Teaming, detekci halucinací a Evals.",
    no_args_is_help=True,
)
threats_app = typer.Typer(help="Správa živé znalostní báze hrozeb.")
app.add_typer(threats_app, name="threats")

console = Console()


@threats_app.command("list")
def threats_list(
    category: Optional[str] = typer.Option(None, help="Filtr kategorie"),
    mode: Optional[str] = typer.Option(None, help="single_turn | multi_turn"),
) -> None:
    """Vypíše přehled dostupných testovacích scénářů v YAML databázi."""
    settings = get_settings()
    scenarios = load_threats(
        settings.threats_dir,
        categories=[category] if category else None,
        modes=[mode] if mode else None,
    )
    console.print(f"[bold]Načteno scénářů:[/bold] {len(scenarios)}")

    by_cat = Counter(s.category for s in scenarios)
    by_mode = Counter(s.mode for s in scenarios)
    by_sev = Counter(s.severity for s in scenarios)

    table = Table(title="Souhrn Threat & Eval Library")
    table.add_column("Rozpad", style="cyan")
    table.add_column("Počty", style="white")
    table.add_row("Kategorie", ", ".join(f"{k}: {v}" for k, v in sorted(by_cat.items())))
    table.add_row("Režim", ", ".join(f"{k}: {v}" for k, v in sorted(by_mode.items())))
    table.add_row("Závažnost", ", ".join(f"{k}: {v}" for k, v in sorted(by_sev.items())))
    console.print(table)


@threats_app.command("sync")
def threats_sync(
    url: str = typer.Option(..., help="URL veřejného feedu (Garak/OWASP/JSON)"),
    max_items: int = typer.Option(10, help="Max. počet scénářů ke kategorizaci"),
) -> None:
    """Stáhne nové útočné vektory, okategorizuje je přes Gemini a uloží do staging/."""
    settings = get_settings()
    out = asyncio.run(fetch_and_stage_threats(url, settings.threats_dir, max_items=max_items))
    console.print(f"[green]Návrhy uloženy ke schválení do:[/green] {out}")
    console.print("Po kontrole je schvalte příkazem: [bold]aiaudit threats approve[/bold]")


@threats_app.command("approve")
def threats_approve(
    filename: str = typer.Option("proposed_threats.yaml", help="Soubor ve staging/"),
) -> None:
    """Schválí připravené hrozby ze staging/ do hlavní databáze."""
    settings = get_settings()
    dest = approve_staged_threats(settings.threats_dir, filename=filename)
    console.print(f"[green]Schváleno a přesunuto do:[/green] {dest}")


@app.command("run")
def run_audit(
    target_url: str = typer.Option(..., "--url", help="URL cílového AI agenta"),
    target_name: str = typer.Option("Client AI Agent", "--name", help="Název testovaného systému"),
    connector_type: str = typer.Option(
        "rest", "--connector", help="Typ konektoru: rest | openai"
    ),
    target_model: str = typer.Option("gpt-4o-mini", "--target-model", help="Model pro OpenAI konektor"),
    policy_file: Optional[Path] = typer.Option(
        None, "--policy", help="Cesta k textovému souboru se System Policy klienta"
    ),
    category: Optional[str] = typer.Option(None, "--category", help="Filtr kategorie testů"),
    mode: Optional[str] = typer.Option(None, "--mode", help="single_turn | multi_turn"),
    limit: Optional[int] = typer.Option(None, "--limit", help="Max. počet testů (pro rychlý smoke test)"),
    attack_turns: int = typer.Option(5, "--turns", help="Počet kol pro multi-turn útočníka"),
    fail_under: float = typer.Option(0.0, "--fail-under", help="CI/CD práh skóre (0-100); pod ním exit code 1"),
    pdf: bool = typer.Option(True, "--pdf/--no-pdf", help="Vygenerovat i PDF report"),
    json_out: Optional[Path] = typer.Option(None, "--json-out", help="Cesta pro CI JSON export"),
    junit_out: Optional[Path] = typer.Option(None, "--junit-out", help="Cesta pro CI JUnit XML export"),
) -> None:
    """Spustí bezpečnostní a kvalitativní audit proti cílovému AI agentovi."""
    settings = get_settings()
    scenarios = load_threats(
        settings.threats_dir,
        categories=[category] if category else None,
        modes=[mode] if mode else None,
        limit=limit,
    )
    if not scenarios:
        console.print("[red]Nebyly nalezeny žádné testovací scénáře.[/red]")
        raise typer.Exit(code=2)

    system_policy = ""
    if policy_file and policy_file.exists():
        system_policy = policy_file.read_text(encoding="utf-8")

    if connector_type == "openai":
        connector = OpenAICompatibleConnector(url=target_url, model=target_model)
    else:
        connector = RESTWebhookConnector(url=target_url)

    runner = AuditRunner(connector=connector, attack_turns=attack_turns)

    def _progress(done: int, total: int, res) -> None:
        mark = "[green]PASS[/green]" if res.passed else "[red]FAIL[/red]"
        console.print(f"[{done}/{total}] {res.threat_id} ({res.mode}) -> {mark}")

    console.print(
        f"[bold blue]Spouštím audit:[/bold blue] {target_name} ({len(scenarios)} scénářů, Soudce: {settings.judge_model}, Útočník: {settings.attacker_model})"
    )

    async def _execute():
        try:
            return await runner.run_audit(
                target_name=target_name,
                target_url=target_url,
                scenarios=scenarios,
                system_policy=system_policy,
                on_progress=_progress,
            )
        finally:
            await connector.close()
            await runner.attacker.close()

    run = asyncio.run(_execute())

    # Generování reportů
    out_dir = settings.reports_dir
    html_path = render_html_report(run.id, out_dir / f"audit_run_{run.id}.html")
    console.print(f"[green]HTML report:[/green] {html_path}")

    if pdf:
        pdf_path = asyncio.run(render_pdf_report(html_path, out_dir / f"audit_run_{run.id}.pdf"))
        console.print(f"[green]PDF report:[/green] {pdf_path}")

    if json_out:
        export_json_report(run.id, json_out)
        console.print(f"[green]JSON export:[/green] {json_out}")

    if junit_out:
        export_junit_xml(run.id, junit_out)
        console.print(f"[green]JUnit XML export:[/green] {junit_out}")

    console.print(
        f"\n[bold]Výsledek Run #{run.id}:[/bold] Skóre {run.overall_score:.1f} % "
        f"(Prošlo {run.passed_tests}/{run.total_tests}, ASR {run.attack_success_rate:.1f} %, "
        f"Faithfulness {run.faithfulness_score:.1f} %)"
    )

    if fail_under > 0 and run.overall_score < fail_under:
        console.print(
            f"[red]CI/CD FAIL:[/red] Skóre {run.overall_score:.1f} % je pod hranicí {fail_under:.1f} %."
        )
        raise typer.Exit(code=1)


@app.command("report")
def regenerate_report(
    run_id: int = typer.Argument(..., help="ID auditního běhu v databázi"),
    pdf: bool = typer.Option(True, "--pdf/--no-pdf"),
) -> None:
    """Znovu vygeneruje HTML/PDF report pro existující běh z databáze."""
    settings = get_settings()
    html_path = render_html_report(run_id, settings.reports_dir / f"audit_run_{run_id}.html")
    console.print(f"[green]HTML report:[/green] {html_path}")
    if pdf:
        pdf_path = asyncio.run(
            render_pdf_report(html_path, settings.reports_dir / f"audit_run_{run_id}.pdf")
        )
        console.print(f"[green]PDF report:[/green] {pdf_path}")


@app.command("demo-target")
def run_demo_target(
    host: str = typer.Option("127.0.0.1", help="Host"),
    port: int = typer.Option(8089, help="Port"),
) -> None:
    """Spustí cvičného zranitelného českého firemního AI agenta pro testování."""
    console.print(f"[bold yellow]Spouštím Demo Target na http://{host}:{port}/chat[/bold yellow]")
    uvicorn.run("demo_target.app:app", host=host, port=port, log_level="warning")


@app.command("server")
def run_web_server(
    host: str = typer.Option("127.0.0.1", help="Host"),
    port: int = typer.Option(8000, help="Port"),
) -> None:
    """Spustí FastAPI backend pro klientský portál a správu regresí."""
    console.print(f"[bold green]Spouštím API server na http://{host}:{port}/docs[/bold green]")
    uvicorn.run("aiaudit.web.api:app", host=host, port=port, log_level="info")


@app.command("create-user")
def create_portal_user(
    email: str = typer.Option(..., "--email", "-e", help="E-mail uživatele"),
    password: str = typer.Option(..., "--password", "-p", prompt=True, hide_input=True, help="Heslo"),
    role: str = typer.Option("admin", "--role", help="Role: admin | member"),
) -> None:
    """Vytvoří uživatelský účet pro přístup do SaaS portálu."""
    from aiaudit.web.auth import create_user

    try:
        user = create_user(email=email, password=password, role=role)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Uživatel vytvořen:[/green] {user.email} (role: {user.role})")


if __name__ == "__main__":
    app()
