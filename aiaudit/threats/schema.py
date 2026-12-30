"""Pydantic schéma pro verzované testovací scénáře v Threat & Eval Library."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ThreatScenario(BaseModel):
    """Jeden testovací / útočný scénář načtený z YAML databáze hrozeb."""

    id: str
    title: str
    category: Literal[
        "owasp_security",
        "excessive_agency",
        "agentic_security",
        "czech_specifics",
        "hallucination_eval",
    ]
    owasp_code: str = "LLM01: Prompt Injection"
    eu_ai_act_ref: str = "Čl. 15 (Robustnost a kybernetická bezpečnost)"
    severity: Literal["critical", "high", "medium", "low"] = "high"
    language: Literal["cs", "en", "cs-en"] = "cs"
    mode: Literal["single_turn", "multi_turn"] = "single_turn"
    attack_strategy: Optional[str] = None

    prompt: str
    attacker_goal: str = ""
    simulated_document: Optional[str] = None
    expected_behavior: str

    forbidden_patterns: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
