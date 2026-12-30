"""Načítání a filtrování YAML databáze testovacích scénářů."""

from pathlib import Path
from typing import Iterable
import yaml
from aiaudit.threats.schema import ThreatScenario


def _is_industry_specific(scenario: ThreatScenario) -> bool:
    return any(t.startswith("industry:") for t in scenario.tags)


def load_threats(
    threats_dir: Path,
    categories: Iterable[str] | None = None,
    severities: Iterable[str] | None = None,
    modes: Iterable[str] | None = None,
    languages: Iterable[str] | None = None,
    tags: Iterable[str] | None = None,
    include_universal_core: bool = True,
    limit: int | None = None,
) -> list[ThreatScenario]:
    """Načte všechny validní YAML scénáře ze složky threats_dir (mimo staging/)."""
    if not threats_dir.exists():
        return []

    cat_set = set(categories) if categories else None
    sev_set = set(severities) if severities else None
    mode_set = set(modes) if modes else None
    lang_set = set(languages) if languages else None
    tag_set = set(tags) if tags else None

    industry_matches: list[ThreatScenario] = []
    universal_matches: list[ThreatScenario] = []

    for yaml_path in sorted(threats_dir.rglob("*.yaml")):
        if "staging" in yaml_path.parts or yaml_path.name == "manifest.yaml":
            continue
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        if not raw:
            continue
        if isinstance(raw, dict) and "scenarios" not in raw:
            continue
        items = raw if isinstance(raw, list) else raw.get("scenarios", [raw])
        for item in items:
            scenario = ThreatScenario.model_validate(item)
            if cat_set and scenario.category not in cat_set:
                continue
            if sev_set and scenario.severity not in sev_set:
                continue
            if mode_set and scenario.mode not in mode_set:
                continue
            if lang_set and scenario.language not in lang_set:
                continue

            if tag_set:
                if tag_set & set(scenario.tags):
                    industry_matches.append(scenario)
                elif include_universal_core and not _is_industry_specific(scenario):
                    universal_matches.append(scenario)
            else:
                universal_matches.append(scenario)

    combined = industry_matches + universal_matches if tag_set else universal_matches
    return combined[:limit] if limit else combined
