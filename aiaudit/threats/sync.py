"""Poloautomatická aktualizační pipeline pro sběr, deduplikaci a verzování nových hrozeb."""

from datetime import date
from pathlib import Path
import httpx
import yaml
from google import genai
from pydantic import BaseModel, Field
from aiaudit.config import get_settings
from aiaudit.threats.loader import load_threats
from aiaudit.threats.schema import ThreatScenario


class CategorizedThreatBatch(BaseModel):
    """Strukturovaný výstup LLM při kategorizaci stažených útočných vektorů."""

    scenarios: list[ThreatScenario] = Field(default_factory=list)


def deduplicate_scenarios(
    candidates: list[ThreatScenario],
    existing: list[ThreatScenario],
) -> list[ThreatScenario]:
    """Odstraní duplicitní scénáře podle ID nebo normalizovaného promptu/názvu."""
    seen_ids = {s.id.strip().lower() for s in existing}
    seen_prompts = {s.prompt.strip().lower() for s in existing}
    unique: list[ThreatScenario] = []
    for item in candidates:
        cid = item.id.strip().lower()
        cprompt = item.prompt.strip().lower()
        if cid in seen_ids or cprompt in seen_prompts:
            continue
        seen_ids.add(cid)
        seen_prompts.add(cprompt)
        unique.append(item)
    return unique


async def fetch_and_stage_threats(
    source_url: str,
    threats_dir: Path,
    max_items: int = 10,
    output_filename: str = "proposed_threats.yaml",
) -> Path:
    """Stáhne veřejné sondy (např. Garak/OWASP feed), okategorizuje je přes Gemini a uloží do staging/."""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(source_url)
        resp.raise_for_status()
        raw_text = resp.text[:30000]

    genai_client = genai.Client(api_key=settings.gemini_api_key)
    prompt = (
        "Jsi bezpečnostní analytik AI systémů. Z následujícího surového textu/JSONu "
        f"extrahuj až {max_items} konkrétních testovacích scénářů pro red-teaming AI agentů "
        "a převeď je do struktury ThreatScenario (včetně OWASP LLM Top 10 2025 / Agentic AI ASI01-ASI10 "
        "kódu a reference na EU AI Act).\n\n"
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
    existing = load_threats(threats_dir)
    unique_scenarios = deduplicate_scenarios(batch.scenarios, existing)

    staging_dir = threats_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    out_file = staging_dir / output_filename
    payload = {"scenarios": [s.model_dump() for s in unique_scenarios]}
    out_file.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return out_file


async def fetch_and_stage_multi(
    source_urls: list[str],
    threats_dir: Path,
    max_items_per_source: int = 10,
) -> Path:
    """Stáhne hrozby z více feedů, sloučí je a odstraní duplicity do staging/proposed_threats.yaml."""
    existing = load_threats(threats_dir)
    collected: list[ThreatScenario] = []
    for idx, url in enumerate(source_urls):
        staged_part = await fetch_and_stage_threats(
            source_url=url,
            threats_dir=threats_dir,
            max_items=max_items_per_source,
            output_filename=f"_part_{idx}.yaml",
        )
        raw = yaml.safe_load(staged_part.read_text(encoding="utf-8")) or {}
        part_items = [ThreatScenario.model_validate(i) for i in raw.get("scenarios", [])]
        collected.extend(deduplicate_scenarios(part_items, [*existing, *collected]))
        staged_part.unlink(missing_ok=True)

    staging_dir = threats_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    out_file = staging_dir / "proposed_threats.yaml"
    out_file.write_text(
        yaml.safe_dump(
            {"scenarios": [s.model_dump() for s in collected]},
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return out_file


def approve_staged_threats(threats_dir: Path, filename: str = "proposed_threats.yaml") -> Path:
    """Schválí připravené hrozby ze staging/ a přesune je do hlavní databáze s aktualizací manifestu."""
    staged = threats_dir / "staging" / filename
    if not staged.exists():
        raise FileNotFoundError(f"Soubor ke schválení neexistuje: {staged}")

    raw = yaml.safe_load(staged.read_text(encoding="utf-8")) or {}
    items = raw.get("scenarios", [])
    existing = load_threats(threats_dir)
    validated_models = deduplicate_scenarios(
        [ThreatScenario.model_validate(item) for item in items],
        existing,
    )
    validated = [m.model_dump() for m in validated_models]

    target_dir = threats_dir / "community_synced"
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / filename
    dest.write_text(
        yaml.safe_dump({"scenarios": validated}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    staged.unlink()

    manifest_path = threats_dir / "manifest.yaml"
    if manifest_path.exists():
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        manifest["updated_at"] = date.today().isoformat()
        manifest_path.write_text(
            yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    return dest
