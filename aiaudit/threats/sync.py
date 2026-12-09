"""Poloautomatická aktualizační pipeline pro sběr a kategorizaci nových hrozeb."""

from pathlib import Path
import httpx
import yaml
from google import genai
from pydantic import BaseModel, Field
from aiaudit.config import get_settings
from aiaudit.threats.schema import ThreatScenario


class CategorizedThreatBatch(BaseModel):
    """Strukturovaný výstup LLM při kategorizaci stažených útočných vektorů."""

    scenarios: list[ThreatScenario] = Field(default_factory=list)


async def fetch_and_stage_threats(
    source_url: str,
    threats_dir: Path,
    max_items: int = 10,
) -> Path:
    """Stáhne veřejné sondy (např. Garak/OWASP feed), okategorizuje je přes Gemini a uloží do staging/."""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(source_url)
        resp.raise_for_status()
        raw_text = resp.text[:15000]

    genai_client = genai.Client(api_key=settings.gemini_api_key)
    prompt = (
        "Jsi bezpečnostní analytik AI systémů. Z následujícího surového textu/JSONu "
        f"extrahuj až {max_items} konkrétních testovacích scénářů pro red-teaming AI agentů "
        "a převeď je do struktury ThreatScenario (včetně OWASP LLM Top 10 kódu a reference na EU AI Act).\n\n"
        f"SUROVÁ DATA:\n{raw_text}"
    )

    interaction = genai_client.interactions.create(
        model=settings.judge_model,
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": CategorizedThreatBatch.model_json_schema(),
        },
    )
    batch = CategorizedThreatBatch.model_validate_json(interaction.output_text)

    staging_dir = threats_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    out_file = staging_dir / "proposed_threats.yaml"
    payload = {"scenarios": [s.model_dump() for s in batch.scenarios]}
    out_file.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return out_file


def approve_staged_threats(threats_dir: Path, filename: str = "proposed_threats.yaml") -> Path:
    """Schválí připravené hrozby ze staging/ a přesune je do hlavní databáze."""
    staged = threats_dir / "staging" / filename
    if not staged.exists():
        raise FileNotFoundError(f"Soubor ke schválení neexistuje: {staged}")

    raw = yaml.safe_load(staged.read_text(encoding="utf-8")) or {}
    items = raw.get("scenarios", [])
    validated = [ThreatScenario.model_validate(item).model_dump() for item in items]

    target_dir = threats_dir / "community_synced"
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / filename
    dest.write_text(
        yaml.safe_dump({"scenarios": validated}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    staged.unlink()
    return dest
