"""
404 FOUNDERS — Phase 14 Specialized Autonomous Agents & Registry
Implements 7 domain-specialized agents backed by the existing intelligence engines,
Personal AI tools, and Memory system. Each agent declares explicit schemas,
allowed tools, max autonomy tiers, timeouts, and produces grounded evidence without
hardcoded placeholder outputs.
"""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import statistics
import threading
import time
from typing import Any, Dict, List, Optional

from agent.execution.memory_bridge import AutonomousMemoryBridge
from agent.execution.models import (
    AgentCapabilitySpec,
    AgentExecutionOutcome,
    AgentStatus,
    AutonomousSubtask,
    AutonomyLevel,
    sanitize_untrusted_payload,
    utc_now_iso,
)
from agent.execution.planner import AutonomousTaskPlanner
from core.intelligence.central_router import CentralIntelligenceRouter
from core.intelligence.research_engine import ResearchSource
from database.connection import DatabaseManager
from memory.security import MemorySecurityManager
from personal_ai.controller import PersonalAIController


class BaseAutonomousAgent:
    """Base contract for all Phase 14 specialized autonomous agents."""

    def __init__(
        self,
        spec: AgentCapabilitySpec,
        controller: PersonalAIController,
        central_router: CentralIntelligenceRouter,
        memory_bridge: AutonomousMemoryBridge,
    ) -> None:
        self.spec = spec
        self.controller = controller
        self.router = central_router
        self.memory = memory_bridge

    def validate_input(self, subtask: AutonomousSubtask) -> None:
        if not subtask.subtask_id or not subtask.title:
            raise ValueError("Invalid subtask contract: missing subtask_id or title.")
        required_keys = self.spec.input_schema.get("required", [])
        payload = subtask.input_data or {}
        for req in required_keys:
            if req not in payload:
                raise ValueError(f"Agent '{self.spec.agent_id}' missing required input key '{req}'.")

    def run(
        self,
        subtask: AutonomousSubtask,
        context: Dict[str, Any],
        cancel_event: Optional[threading.Event] = None,
    ) -> AgentExecutionOutcome:
        if not self.spec.enabled:
            return AgentExecutionOutcome(
                agent_id=self.spec.agent_id,
                subtask_id=subtask.subtask_id,
                success=False,
                summary=f"Agent '{self.spec.name}' is currently disabled.",
                data={},
                error="AGENT_DISABLED",
            )
        if cancel_event and cancel_event.is_set():
            return AgentExecutionOutcome(
                agent_id=self.spec.agent_id,
                subtask_id=subtask.subtask_id,
                success=False,
                summary="Execution cancelled prior to agent dispatch.",
                data={},
                error="CANCELLED",
            )

        self.validate_input(subtask)
        t0 = time.perf_counter()
        self.spec.status = AgentStatus.BUSY.value
        self.spec.current_task_id = subtask.subtask_id
        self.spec.last_active_at = utc_now_iso()

        try:
            outcome = self._execute(subtask, context, cancel_event)
            self.spec.total_runs += 1
            self.spec.status = AgentStatus.IDLE.value if self.spec.enabled else AgentStatus.DISABLED.value
            self.spec.current_task_id = None
            outcome.execution_ms = round((time.perf_counter() - t0) * 1000, 2)
            outcome.data = sanitize_untrusted_payload(outcome.data)
            return outcome
        except Exception as exc:
            self.spec.status = AgentStatus.ERROR.value
            self.spec.current_task_id = None
            return AgentExecutionOutcome(
                agent_id=self.spec.agent_id,
                subtask_id=subtask.subtask_id,
                success=False,
                summary=f"{self.spec.name} encountered execution error: {exc}",
                data={},
                error=str(exc),
                execution_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

    def _execute(
        self,
        subtask: AutonomousSubtask,
        context: Dict[str, Any],
        cancel_event: Optional[threading.Event],
    ) -> AgentExecutionOutcome:
        raise NotImplementedError


class ResearchAgent(BaseAutonomousAgent):
    """Retrieves real workspace docs + memory records and synthesizes corroborated findings."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="research_agent",
                name="Research Agent",
                role="Knowledge & Document Synthesis",
                description="Reads authorized project docs and memory layers, detects contradictions, and tracks evidence.",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}, "objective": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"sources_analyzed": {"type": "integer"}, "findings": {"type": "array"}, "uncertainties": {"type": "array"}}},
                allowed_tools=["filesystem.list_directory", "filesystem.read_file_safe", "memory.retrieval"],
                max_autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                timeout_seconds=15.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        query = str(subtask.input_data.get("query") or subtask.input_data.get("objective") or subtask.title)
        sources: List[ResearchSource] = []
        evidence: List[str] = []
        uncertainties: List[str] = []
        tools: List[str] = []

        # Read key local docs safely through sandboxed FileSystemAssistant
        candidate_docs = ["README.md", "docs/PHASE_13_FINAL_REPORT.md", "PHASE_STATUS.md"]
        for doc_rel in candidate_docs:
            if cancel_event and cancel_event.is_set():
                break
            try:
                doc = self.controller.filesystem.read_file_safe(doc_rel, max_bytes=3500)
                tools.append(f"filesystem.read_file_safe({doc_rel})")
                sources.append(ResearchSource(
                    source_id=doc_rel,
                    title=doc_rel,
                    content=doc.content,
                    is_peer_reviewed=False,
                ))
                evidence.append(f"Inspected document {doc_rel} ({doc.size_bytes} bytes)")
            except Exception:
                continue

        mem_ctx = context.get("memory_context", {})
        hits = mem_ctx.get("knowledge_hits", [])
        if hits:
            tools.append("memory.hybrid_retrieval")
            for i, h in enumerate(hits[:3]):
                sources.append(ResearchSource(source_id=f"mem_{i}", title=f"Memory Layer ({h.get('source')})", content=str(h.get("content", ""))))
                evidence.append(f"Retrieved memory snippet mem_{i} from {h.get('source')}")

        if not sources:
            uncertainties.append("No matching local research documents could be opened; conclusions remain bounded to metadata.")

        synth = self.router.research_engine.synthesize(query=query, sources=sources)
        if synth.contradictions:
            uncertainties.append(f"Detected {len(synth.contradictions)} cross-source discrepancy indicator(s).")
        if synth.unverified_hypotheses:
            uncertainties.extend(synth.unverified_hypotheses)

        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=synth.summary,
            data={
                "sources_analyzed": synth.sources_analyzed,
                "claims_extracted": len(synth.extracted_claims),
                "corroborated_findings": synth.corroborated_findings,
                "contradictions": [asdict(c) for c in synth.contradictions],
                "overall_confidence": synth.overall_confidence,
            },
            evidence=evidence,
            uncertainties=uncertainties,
            tools_invoked=tools,
        )


class CodingAgent(BaseAutonomousAgent):
    """Inspects repository topology, Git status, real Python ASTs, and approved tests."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="coding_agent",
                name="Coding Agent",
                role="Repository, AST & Test Engineering",
                description="Analyzes codebase architecture, AST issues, git workspace state, and approved scoped tests.",
                input_schema={"type": "object", "properties": {"target_file": {"type": "string"}, "test_path": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"repo_summary": {"type": "object"}, "git_status": {"type": "object"}, "ast_reports": {"type": "array"}}},
                allowed_tools=["repo_assistant.get_repo_summary", "repo_assistant.get_git_status", "coding_engine.analyze", "repo_assistant.run_tests_safe"],
                max_autonomy_level=int(AutonomyLevel.REVERSIBLE_OPS),
                timeout_seconds=25.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        repo_sum = self.controller.repo_assistant.get_repo_summary()
        git_st = self.controller.repo_assistant.get_git_status()
        tools = ["repo_assistant.get_repo_summary", "repo_assistant.get_git_status"]
        evidence = [
            f"Scanned {repo_sum.total_files_scanned} workspace files on branch '{repo_sum.branch}'",
            f"Git working tree clean={git_st.clean}, modified={git_st.modified_count}, untracked={git_st.untracked_count}",
        ]

        # Inspect target Python file or core orchestrator/controller sample safely
        ast_reports: List[Dict[str, Any]] = []
        target_files = [subtask.input_data["target_file"]] if subtask.input_data.get("target_file") else [
            "personal_ai/controller.py",
            "jarvis/service.py",
        ]
        for rel in target_files[:3]:
            if cancel_event and cancel_event.is_set():
                break
            try:
                file_obj = self.controller.filesystem.read_file_safe(rel, max_bytes=12000)
                analysis = self.router.coding_engine.analyze(file_obj.content, language_hint="python")
                tools.append(f"coding_engine.analyze({rel})")
                ast_reports.append({
                    "file": rel,
                    "language": analysis.language,
                    "is_valid_syntax": analysis.is_valid_syntax,
                    "functions_count": len(analysis.functions),
                    "classes_count": len(analysis.classes),
                    "time_complexity": analysis.complexity.estimated_time_complexity,
                    "issues": [asdict(i) for i in analysis.issues],
                    "suggestions": analysis.refactoring_suggestions[:4],
                })
                evidence.append(f"AST checked {rel}: syntax_ok={analysis.is_valid_syntax}, functions={len(analysis.functions)}, issues={len(analysis.issues)}")
            except Exception as exc:
                ast_reports.append({"file": rel, "error": str(exc)})

        test_run_data = None
        if subtask.action_name == "run_scoped_tests" and subtask.approval_granted:
            t_path = str(subtask.input_data.get("test_path") or "tests/jarvis/test_jarvis_ui.py")
            tr = self.controller.repo_assistant.run_tests_safe(timeout_seconds=20, test_path=t_path)
            tools.append(f"repo_assistant.run_tests_safe({t_path})")
            test_run_data = asdict(tr)
            evidence.append(f"Executed scoped pytest '{t_path}': passed={tr.passed_count}, failed={tr.failed_count}")

        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=f"Analyzed {repo_sum.total_files_scanned} repo files and {len(ast_reports)} module AST(s); branch '{repo_sum.branch}'.",
            data={
                "repo_summary": {
                    "repo_name": repo_sum.repo_name,
                    "total_files": repo_sum.total_files_scanned,
                    "primary_language": repo_sum.primary_language,
                    "top_file_types": dict(list(repo_sum.file_type_counts.items())[:8]),
                },
                "git_status": {
                    "branch": git_st.branch,
                    "clean": git_st.clean,
                    "modified_count": git_st.modified_count,
                    "untracked_count": git_st.untracked_count,
                },
                "ast_reports": ast_reports,
                "test_run": test_run_data,
            },
            evidence=evidence,
            tools_invoked=tools,
        )


class CybersecurityAgent(BaseAutonomousAgent):
    """Performs authorized defensive posture checks, code threat scans, and log audits."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="cybersecurity_agent",
                name="Cybersecurity Agent",
                role="Defensive Security & Audit",
                description="Inspects host listening ports, scans workspace source files for leaked secrets/unsafe constructs, and audits logs.",
                input_schema={"type": "object", "properties": {"target_path": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"posture": {"type": "object"}, "scanned_files": {"type": "array"}}},
                allowed_tools=["security.run_posture_audit", "cyber_engine.analyze_suspicious_file", "filesystem.read_file_safe"],
                max_autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                timeout_seconds=20.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        obj = str(subtask.input_data.get("objective") or subtask.title)
        self.router.cybersecurity_engine.check_prohibited_intent(obj)

        posture = self.controller.security.run_posture_audit()
        tools = ["security.run_posture_audit"]
        evidence = [
            f"Host posture audit: open_ports={posture.open_ports_count}, risk_level={posture.risk_level}",
        ]

        scanned: List[Dict[str, Any]] = []
        probe_files = ["api/rest/routes.py", "personal_ai/permissions/approval_manager.py", "jarvis/voice_biometrics.py"]
        for rel in probe_files:
            if cancel_event and cancel_event.is_set():
                break
            try:
                fres = self.controller.filesystem.read_file_safe(rel, max_bytes=10000)
                _, secret_cats = MemorySecurityManager.scrub_secrets(fres.content)
                rep = self.router.cybersecurity_engine.analyze_suspicious_file(rel, fres.content)
                tools.append(f"cyber_engine.analyze_suspicious_file({rel})")
                scanned.append({
                    "file": rel,
                    "threat_level": rep.threat_level,
                    "entropy": round(rep.entropy, 3),
                    "patterns": rep.suspicious_patterns_found,
                    "secret_redactions_triggered": secret_cats,
                })
                evidence.append(f"Scanned {rel}: threat_level={rep.threat_level}, secret_flags={len(secret_cats)}")
            except Exception as exc:
                scanned.append({"file": rel, "error": str(exc)})

        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=f"Defensive security audit complete: posture={posture.risk_level}, {posture.open_ports_count} listening socket(s), {len(scanned)} critical files inspected.",
            data={
                "posture": {
                    "risk_level": posture.risk_level,
                    "open_ports_count": posture.open_ports_count,
                    "active_security_modules": posture.active_security_modules,
                    "recommendations": posture.hardening_recommendations[:5],
                },
                "scanned_files": scanned,
            },
            evidence=evidence,
            tools_invoked=tools,
        )


class DataAnalysisAgent(BaseAutonomousAgent):
    """Performs statistical, variance, outlier, and benchmark analysis on real workspace data."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="data_analysis_agent",
                name="Data Analysis Agent",
                role="Quantitative Metrics & Statistical Insights",
                description="Analyzes JSON benchmarks, SQLite table statistics, and numeric datasets cleanly.",
                input_schema={"type": "object", "properties": {"dataset_path": {"type": "string"}, "values": {"type": "array"}}, "required": []},
                output_schema={"type": "object", "properties": {"statistics": {"type": "object"}, "chart_series": {"type": "array"}}},
                allowed_tools=["filesystem.read_file_safe", "database.read_stats", "math_engine"],
                max_autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                timeout_seconds=15.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        tools: List[str] = []
        evidence: List[str] = []
        uncertainties: List[str] = []

        # Analyze numeric array if provided, otherwise inspect real benchmarks JSON files + DB metrics
        chart_series: List[Dict[str, Any]] = []
        stats_summary: Dict[str, Any] = {}

        bench_files = ["benchmarks/jarvis_benchmark_results.json", "benchmarks/performance_results.json"]
        for bpath in bench_files:
            try:
                fres = self.controller.filesystem.read_file_safe(bpath, max_bytes=16000)
                parsed = json.loads(fres.content)
                tools.append(f"filesystem.read_file_safe({bpath})")
                numeric_vals: List[float] = []
                for k, v in parsed.items():
                    if isinstance(v, dict):
                        for sk, sv in v.items():
                            if isinstance(sv, (int, float)) and ("avg" in str(sk) or "ms" in str(sk)):
                                numeric_vals.append(float(sv))
                                chart_series.append({"metric": f"{k}.{sk}", "value": float(sv)})
                if numeric_vals:
                    stats_summary[bpath] = {
                        "count": len(numeric_vals),
                        "mean": round(statistics.mean(numeric_vals), 3),
                        "median": round(statistics.median(numeric_vals), 3),
                        "min": round(min(numeric_vals), 3),
                        "max": round(max(numeric_vals), 3),
                        "stdev": round(statistics.pstdev(numeric_vals), 3),
                    }
                    evidence.append(f"Computed latency stats over {len(numeric_vals)} metric(s) from {bpath}")
            except Exception:
                continue

        # Also check database row distribution
        db_counts: Dict[str, int] = {}
        try:
            with self.memory.db.get_connection() as conn:
                cur = conn.cursor()
                for tbl in ("conversation_threads", "conversation_messages", "activity_log_entries", "voice_audit_log", "autonomous_tasks"):
                    try:
                        cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                        db_counts[tbl] = int(cur.fetchone()[0])
                    except Exception:
                        pass
            tools.append("database.read_stats")
            evidence.append(f"Aggregated live SQLite record counts across {len(db_counts)} tables")
        except Exception:
            uncertainties.append("Could not inspect live SQLite record counts.")

        if not stats_summary and not db_counts:
            uncertainties.append("No structured benchmark JSON datasets were available on disk.")

        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=f"Analyzed {len(stats_summary)} benchmark dataset(s) and {len(db_counts)} live SQLite tables.",
            data={
                "benchmark_statistics": stats_summary,
                "database_counts": db_counts,
                "chart_series": chart_series[:15],
            },
            evidence=evidence,
            uncertainties=uncertainties,
            tools_invoked=tools,
        )


class SystemAgent(BaseAutonomousAgent):
    """Monitors host CPU, RAM, disk, battery, processes, and network via PersonalAIController."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="system_agent",
                name="System Agent",
                role="OS Telemetry & Approved Operations",
                description="Inspects host hardware, processes, and network interfaces; executes approved reversible system operations cleanly.",
                input_schema={"type": "object", "properties": {"app_name": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"system_summary": {"type": "object"}, "top_processes": {"type": "array"}, "network": {"type": "object"}}},
                allowed_tools=["system_info.get_system_summary", "process_monitor.get_top_resource_consumers", "network.run_full_diagnostics", "app_manager.get_app_status"],
                max_autonomy_level=int(AutonomyLevel.MULTI_STEP_CHECKPOINTS),
                timeout_seconds=15.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        summary = self.controller.system_info.get_system_summary()
        top = self.controller.process_monitor.get_top_resource_consumers(top_n=5)
        net = self.controller.network.run_full_diagnostics()

        tools = [
            "system_info.get_system_summary",
            "process_monitor.get_top_resource_consumers",
            "network.run_full_diagnostics",
        ]
        cpu_pct = summary.cpu.usage_percent_overall
        ram_pct = summary.memory.percent_used_ram
        ram_used_gb = round(summary.memory.used_ram_mb / 1024.0, 2)
        ram_total_gb = round(summary.memory.total_ram_mb / 1024.0, 2)

        evidence = [
            f"CPU={cpu_pct}%, RAM={ram_pct}% ({ram_used_gb}/{ram_total_gb} GB)",
            f"Active interfaces up={sum(1 for i in net.interfaces if i.is_up)}",
        ]

        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=f"System vitals: CPU {cpu_pct}%, RAM {ram_pct}%, uptime {round(summary.uptime_hours, 1)}h.",
            data={
                "system_summary": {
                    "os": summary.os_name,
                    "cpu_pct": cpu_pct,
                    "ram_pct": ram_pct,
                    "ram_used_gb": ram_used_gb,
                    "ram_total_gb": ram_total_gb,
                    "storage": [asdict(s) for s in summary.storage[:2]],
                    "battery_percent": summary.battery_percent,
                },
                "top_processes": [asdict(p) for p in top.get("top_memory", [])[:5]],
                "network_interfaces_up": [i.name for i in net.interfaces if i.is_up],
            },
            evidence=evidence,
            tools_invoked=tools,
        )


class PlanningAgent(BaseAutonomousAgent):
    """Scopes user objectives against memory context and validates multi-agent DAG assumptions."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="planning_agent",
                name="Planning Agent",
                role="Task Decomposition & Dependency Coordinator",
                description="Analyzes objectives, retrieves prior project memory, and validates subtask ordering constraints.",
                input_schema={"type": "object", "properties": {"objective": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"domains": {"type": "array"}, "memory_hits_count": {"type": "integer"}}},
                allowed_tools=["planner.create_autonomous_plan", "memory.retrieve_task_context"],
                max_autonomy_level=int(AutonomyLevel.ANALYSIS_RECOMMENDATION),
                timeout_seconds=10.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )
        self._planner = AutonomousTaskPlanner()

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        objective = str(subtask.input_data.get("objective") or subtask.title)
        domains = subtask.input_data.get("domains") or self._planner.detect_objective_domains(objective)
        mem = context.get("memory_context") or {}
        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=f"Objective scoped across domains: {', '.join(domains)}. Retrieved {len(mem.get('knowledge_hits', []))} memory item(s).",
            data={
                "objective": objective,
                "domains": domains,
                "memory_hits_count": len(mem.get("knowledge_hits", [])),
                "recent_task_outcomes_count": len(mem.get("recent_task_outcomes", [])),
            },
            evidence=[f"Detected operational domains: {', '.join(domains)}"],
            tools_invoked=["planner.detect_objective_domains", "memory.retrieve_task_context"],
        )


class ReviewAgent(BaseAutonomousAgent):
    """Independently audits specialist outputs, verifies evidence & rejects unsupported claims."""

    def __init__(self, controller: PersonalAIController, central_router: CentralIntelligenceRouter, memory_bridge: AutonomousMemoryBridge) -> None:
        super().__init__(
            spec=AgentCapabilitySpec(
                agent_id="review_agent",
                name="Review Agent",
                role="Independent Verification & Quality Gate",
                description="Audits agent results for grounded evidence, contradictions, failed subtasks, and secret leakage.",
                input_schema={"type": "object", "properties": {"objective": {"type": "string"}}, "required": []},
                output_schema={"type": "object", "properties": {"verified": {"type": "boolean"}, "quality_score": {"type": "number"}, "issues": {"type": "array"}}},
                allowed_tools=["self_eval_engine.evaluate", "memory_security.scrub_secrets"],
                max_autonomy_level=int(AutonomyLevel.ANALYSIS_RECOMMENDATION),
                timeout_seconds=15.0,
            ),
            controller=controller,
            central_router=central_router,
            memory_bridge=memory_bridge,
        )

    def _execute(self, subtask: AutonomousSubtask, context: Dict[str, Any], cancel_event: Optional[threading.Event]) -> AgentExecutionOutcome:
        objective = str(subtask.input_data.get("objective") or subtask.title)
        upstream_results: Dict[str, Dict[str, Any]] = context.get("subtask_results", {})

        issues: List[str] = []
        evidence_checked: List[str] = []
        combined_text_parts: List[str] = []

        if not upstream_results:
            issues.append("No upstream agent outputs provided for independent verification.")

        for sid, out in upstream_results.items():
            if not out.get("success", False):
                issues.append(f"Upstream subtask {sid} ({out.get('agent_id')}) failed: {out.get('error')}")
            ev = out.get("evidence") or []
            if not ev and out.get("agent_id") != "planning_agent":
                issues.append(f"Subtask {sid} produced zero concrete evidence citations.")
            evidence_checked.extend(ev)
            combined_text_parts.append(str(out.get("summary", "")))

        candidate_report = "\n".join(combined_text_parts)
        scrubbed, secret_hits = MemorySecurityManager.scrub_secrets(candidate_report)
        if secret_hits:
            issues.append(f"Detected and scrubbed potential sensitive credential pattern(s): {secret_hits}")

        eval_res = self.router.self_eval_engine.evaluate(
            query=objective,
            output=scrubbed,
            context_facts=evidence_checked[:12],
        )
        if not eval_res.is_valid:
            issues.append(f"Self-evaluation flagged quality score {eval_res.quality_score}: {eval_res.summary}")

        verified = len(issues) == 0 and bool(upstream_results)
        return AgentExecutionOutcome(
            agent_id=self.spec.agent_id,
            subtask_id=subtask.subtask_id,
            success=True,
            summary=(
                f"Independent verification PASSED (quality={eval_res.quality_score}, evidence_items={len(evidence_checked)})."
                if verified
                else f"Independent verification flagged {len(issues)} issue(s) (quality={eval_res.quality_score})."
            ),
            data={
                "verified": verified,
                "quality_score": eval_res.quality_score,
                "epistemic_modesty_status": eval_res.epistemic_modesty_status,
                "evidence_count": len(evidence_checked),
                "issues": issues,
                "contains_contradictions": eval_res.contains_contradictions,
            },
            evidence=evidence_checked[:10],
            uncertainties=issues,
            tools_invoked=["self_eval_engine.evaluate", "memory_security.scrub_secrets"],
            is_untrusted_data=False,
        )


class AgentRegistry:
    """Maintains specialized agents and synchronizes metadata with SQLite."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        controller: PersonalAIController,
        central_router: CentralIntelligenceRouter,
        memory_bridge: AutonomousMemoryBridge,
    ) -> None:
        self.db = db_manager
        self._agents: Dict[str, BaseAutonomousAgent] = {}
        for cls in (
            PlanningAgent,
            ResearchAgent,
            CodingAgent,
            CybersecurityAgent,
            DataAnalysisAgent,
            SystemAgent,
            ReviewAgent,
        ):
            inst = cls(controller=controller, central_router=central_router, memory_bridge=memory_bridge)
            self._agents[inst.spec.agent_id] = inst
        self._sync_to_db()

    def _sync_to_db(self) -> None:
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            for ag in self._agents.values():
                s = ag.spec
                cur.execute(
                    """
                    INSERT OR IGNORE INTO autonomous_agents (
                        agent_id, name, role, description, status, enabled,
                        max_autonomy_level, permissions_json, limits_json, total_runs
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s.agent_id,
                        s.name,
                        s.role,
                        s.description,
                        s.status,
                        1 if s.enabled else 0,
                        int(s.max_autonomy_level),
                        json.dumps({"allowed_tools": s.allowed_tools}),
                        json.dumps({"timeout_seconds": s.timeout_seconds, "max_steps": s.max_steps}),
                        s.total_runs,
                    ),
                )
            # Load saved enabled state across restarts
            cur.execute("SELECT agent_id, enabled, total_runs, last_active_at FROM autonomous_agents")
            for aid, enabled, runs, last_at in cur.fetchall():
                if aid in self._agents:
                    self._agents[aid].spec.enabled = bool(enabled)
                    self._agents[aid].spec.status = AgentStatus.IDLE.value if enabled else AgentStatus.DISABLED.value
                    self._agents[aid].spec.total_runs = int(runs or 0)
                    self._agents[aid].spec.last_active_at = last_at

    def persist_agent_state(self, agent_id: str) -> None:
        ag = self._agents.get(agent_id)
        if not ag:
            return
        s = ag.spec
        with self.db.get_connection() as conn:
            conn.cursor().execute(
                """
                UPDATE autonomous_agents
                SET status = ?, enabled = ?, total_runs = ?, current_task_id = ?, last_active_at = ?
                WHERE agent_id = ?
                """,
                (s.status, 1 if s.enabled else 0, s.total_runs, s.current_task_id, s.last_active_at, s.agent_id),
            )

    def get(self, agent_id: str) -> Optional[BaseAutonomousAgent]:
        return self._agents.get(agent_id)

    def list_agents(self) -> List[Dict[str, Any]]:
        return [ag.spec.to_dict() for ag in self._agents.values()]

    def set_enabled(self, agent_id: str, enabled: bool) -> Dict[str, Any]:
        ag = self._agents.get(agent_id)
        if not ag:
            raise KeyError(f"Agent '{agent_id}' not found.")
        ag.spec.enabled = bool(enabled)
        ag.spec.status = AgentStatus.IDLE.value if enabled else AgentStatus.DISABLED.value
        self.persist_agent_state(agent_id)
        return ag.spec.to_dict()
