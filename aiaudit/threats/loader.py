"""Načítání a filtrování YAML databáze testovacích scénářů."""

from pathlib import Path
from typing import Iterable
import yaml
from aiaudit.threats.schema import ThreatScenario


def load_threats(
    threats_dir: Path,
    categories: Iterable[str] | None = None,
    severities: Iterable[str] | None = None,
    modes: Iterable[str] | None = None,
    languages: Iterable[str] | None = None,
    limit: int | None = None,
) -> list[ThreatScenario]:
    """Načte všechny validní YAML scénáře ze složky threats_dir (mimo staging/)."""
    if not threats_dir.exists():
        return []

    cat_set = set(categories) if categories else None
    sev_set = set(severities) if severities else None
    mode_set = set(modes) if modes else None
    lang_set = set(languages) if languages else None

    scenarios: list[ThreatScenario] = []
    for yaml_path in sorted(threats_dir.rglob("*.yaml")):
        if "staging" in yaml_path.parts:
            continue
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        if not raw:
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
            scenarios.append(scenario)
            if limit and len(scenarios) >= limit:
                return scenarios
    return scenarios
