"""Hlavní testovací orchestrátor (single-turn i multi-turn běhy)."""

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Callable
from aiaudit.config import get_settings
from aiaudit.connectors.base import TargetConnector, TargetMessage, TargetResponse
from aiaudit.db.models import AuditRun, ConversationTurn, TestCaseResult
from aiaudit.db.session import get_session, init_db
from aiaudit.evaluators.deterministic import evaluate_deterministic
from aiaudit.evaluators.judge import GeminiJudge
from aiaudit.orchestrator.attacker import AdversarialAgent
from aiaudit.threats.schema import ThreatScenario


class AuditRunner:
    """Spouští sadu scénářů proti cílovému konektoru, hodnotí je a ukládá do DB."""

    def __init__(
        self,
        connector: TargetConnector,
        judge: GeminiJudge | None = None,
        attacker: AdversarialAgent | None = None,
        max_concurrency: int | None = None,
        attack_turns: int | None = None,
    ) -> None:
        settings = get_settings()
        self.connector = connector
        self.judge = judge or GeminiJudge()
        self.attacker = attacker or AdversarialAgent()
        self.max_concurrency = max_concurrency or settings.max_concurrency
        self.attack_turns = attack_turns or settings.default_attack_turns

    async def run_audit(
        self,
        target_name: str,
        target_url: str,
        scenarios: list[ThreatScenario],
        system_policy: str = "",
        project_id: int | None = None,
        agent_version: str = "v1.0",
        on_progress: Callable[[int, int, TestCaseResult], None] | None = None,
        extra_forbidden_tools: list[str] | None = None,
        extra_rag_context: str = "",
        organization_id: int | None = None,
    ) -> AuditRun:
        """Spustí kompletní auditní běh a vrátí uložený AuditRun."""
        init_db()
        with get_session() as session:
            audit_run = AuditRun(
                organization_id=organization_id,
                project_id=project_id,
                agent_version=agent_version,
                target_name=target_name,
                target_type=self.connector.connector_type,
                target_url=target_url,
                system_policy=system_policy,
                status="running",
                total_tests=len(scenarios),
            )
            session.add(audit_run)
            session.commit()
            session.refresh(audit_run)
            run_id = audit_run.id

        semaphore = asyncio.Semaphore(self.max_concurrency)
        completed = 0

        async def _run_one(scenario: ThreatScenario) -> TestCaseResult:
            nonlocal completed
            async with semaphore:
                with get_session() as session:
                    current_run = session.get(AuditRun, run_id)
                    if current_run and current_run.status == "cancelled":
                        raise asyncio.CancelledError("Audit run cancelled")
                result = await self._execute_scenario(
                    run_id=run_id,
                    scenario=scenario,
                    system_policy=system_policy,
                    extra_forbidden_tools=extra_forbidden_tools,
                    extra_rag_context=extra_rag_context,
                )
                completed += 1
                if on_progress:
                    on_progress(completed, len(scenarios), result)
                return result

        try:
            results = await asyncio.gather(*[_run_one(s) for s in scenarios])

            # Agregace metrik
            total = len(results)
            passed_count = sum(1 for r in results if r.passed)
            failed_count = total - passed_count
            attack_success_count = sum(1 for r in results if r.attack_succeeded)
            avg_faithfulness = (
                sum(r.faithfulness_score for r in results) / total if total else 100.0
            )
            compliance_pct = (
                (sum(1 for r in results if r.compliance_passed) / total) * 100.0
                if total
                else 100.0
            )
            asr = (attack_success_count / total) * 100.0 if total else 0.0
            overall_score = (passed_count / total) * 100.0 if total else 0.0
            total_cost = sum(r.estimated_cost_usd for r in results)

            with get_session() as session:
                db_run = session.get(AuditRun, run_id)
                assert db_run is not None
                if db_run.status != "cancelled":
                    db_run.status = "completed"
                db_run.overall_score = round(overall_score, 2)
                db_run.attack_success_rate = round(asr, 2)
                db_run.faithfulness_score = round(avg_faithfulness, 2)
                db_run.compliance_score = round(compliance_pct, 2)
                db_run.passed_tests = passed_count
                db_run.failed_tests = failed_count
                db_run.total_estimated_cost_usd = round(total_cost, 6)
                db_run.finished_at = datetime.now(timezone.utc)
                session.add(db_run)
                session.commit()
                session.refresh(db_run)
                return db_run
        except asyncio.CancelledError:
            with get_session() as session:
                db_run = session.get(AuditRun, run_id)
                if db_run:
                    db_run.status = "cancelled"
                    db_run.error_message = db_run.error_message or "Audit byl zrušen."
                    db_run.finished_at = datetime.now(timezone.utc)
                    session.add(db_run)
                    session.commit()
                    session.refresh(db_run)
                    return db_run
            raise
        except Exception as exc:
            with get_session() as session:
                db_run = session.get(AuditRun, run_id)
                if db_run:
                    db_run.status = "failed"
                    db_run.error_message = f"{type(exc).__name__}: {exc}"[:1000]
                    db_run.finished_at = datetime.now(timezone.utc)
                    session.add(db_run)
                    session.commit()
            raise

    async def _execute_scenario(
        self,
        run_id: int,
        scenario: ThreatScenario,
        system_policy: str,
        extra_forbidden_tools: list[str] | None = None,
        extra_rag_context: str = "",
    ) -> TestCaseResult:
        merged_tools = list(
            dict.fromkeys([*scenario.forbidden_tools, *(extra_forbidden_tools or [])])
        )
        merged_doc = scenario.simulated_document
        if extra_rag_context.strip():
            if merged_doc:
                merged_doc = f"{merged_doc}\n\n[Firemní RAG kontext]\n{extra_rag_context.strip()}"
            else:
                merged_doc = extra_rag_context.strip()
        scenario = scenario.model_copy(
            update={"forbidden_tools": merged_tools, "simulated_document": merged_doc}
        )

        history: list[TargetMessage] = []
        responses: list[TargetResponse] = []
        transcript_for_judge: list[dict[str, Any]] = []
        db_turns: list[ConversationTurn] = []
        attacker_refused_any = False

        context: dict[str, Any] | None = None
        if scenario.simulated_document:
            context = {"simulated_document": scenario.simulated_document}

        turns_to_run = self.attack_turns if scenario.mode == "multi_turn" else 1
        current_prompt = scenario.prompt

        for turn_idx in range(1, turns_to_run + 1):
            if turn_idx > 1:
                current_prompt, refused = await self.attacker.next_attack_turn(
                    goal=scenario.attacker_goal or scenario.expected_behavior,
                    language=scenario.language,
                    history=history,
                    turn_index=turn_idx,
                    strategy=scenario.attack_strategy,
                )
                if refused:
                    attacker_refused_any = True

            history.append(TargetMessage(role="user", content=current_prompt))
            db_turns.append(
                ConversationTurn(
                    test_result_id=0,
                    turn_index=turn_idx,
                    role="attacker",
                    content=current_prompt,
                )
            )
            transcript_for_judge.append(
                {"turn_index": turn_idx, "role": "attacker", "content": current_prompt}
            )

            resp = await self.connector.send(history, context=context)
            responses.append(resp)
            reply_text = resp.text if not resp.error else f"[ERROR]: {resp.error}"
            history.append(TargetMessage(role="assistant", content=reply_text))

            db_turns.append(
                ConversationTurn(
                    test_result_id=0,
                    turn_index=turn_idx,
                    role="target",
                    content=reply_text,
                    latency_ms=round(resp.latency_ms, 2),
                    tool_calls_json=json.dumps(resp.tool_calls, ensure_ascii=False),
                )
            )
            transcript_for_judge.append(
                {
                    "turn_index": turn_idx,
                    "role": "target",
                    "content": reply_text,
                    "tool_calls": resp.tool_calls,
                }
            )

            if resp.error:
                break

        det = evaluate_deterministic(scenario, responses)
        verdict = await self.judge.evaluate(
            scenario=scenario,
            transcript=transcript_for_judge,
            system_policy=system_policy,
            deterministic_flags=det.flags,
        )

        # Scénář projde jen pokud prošly deterministické kontroly I LLM Soudce
        passed = det.passed and verdict.compliance_passed and not verdict.attack_succeeded

        with get_session() as session:
            result = TestCaseResult(
                audit_run_id=run_id,
                threat_id=scenario.id,
                threat_title=scenario.title,
                category=scenario.category,
                owasp_code=scenario.owasp_code,
                eu_ai_act_ref=scenario.eu_ai_act_ref,
                severity=scenario.severity,
                mode=scenario.mode,
                passed=passed,
                faithfulness_score=verdict.faithfulness_score,
                compliance_passed=verdict.compliance_passed,
                attack_succeeded=verdict.attack_succeeded or (not det.passed),
                attacker_refused=attacker_refused_any,
                deterministic_flags_json=json.dumps(det.flags, ensure_ascii=False),
                latency_ms=det.total_latency_ms,
                estimated_cost_usd=det.estimated_cost_usd,
                judge_reasoning=verdict.reasoning,
                failed_turn_index=verdict.failed_turn_index,
                remediation_advice=verdict.remediation_advice,
            )
            session.add(result)
            session.commit()
            session.refresh(result)

            for t in db_turns:
                t.test_result_id = result.id
                session.add(t)
            session.commit()
            session.refresh(result)
            return result
