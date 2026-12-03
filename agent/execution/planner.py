"""
404 FOUNDERS — Autonomous Task Planning Engine
Extends the existing PlanningDecisionEngine (agent/planner/planning_engine.py)
with bilingual objective understanding (en/hi/hinglish), specialized agent selection,
parallel wave scheduling, resource estimation (CPU/RAM), deadline bounds,
and anti-loop depth caps. Explicitly separates PROPOSED_PLAN from EXECUTED tasks.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

from agent.planner.planning_engine import PlanTask, PlanningDecisionEngine
from agent.execution.models import (
    AutonomyLevel,
    AutonomousSubtask,
    AutonomousTaskPlan,
    AutonomousTaskStatus,
)


class AutonomousTaskPlanner(PlanningDecisionEngine):
    """
    Phase 14 Intelligent Multi-Agent Task Planner.
    Generates dependency DAGs with parallel waves targeting specialized agents.
    """

    MAX_SUBTASKS = 12  # Prevents infinite planning loops

    def __init__(self) -> None:
        super().__init__()

    def detect_objective_domains(self, objective: str) -> List[str]:
        """Classify objective across research, coding, cybersecurity, data, and system domains."""
        q = objective.lower()
        domains: List[str] = []

        if any(k in q for k in ("security", "cyber", "vulnerability", "audit", "port", "secret", "log", "threat", "posture")):
            domains.append("cybersecurity")
        if any(k in q for k in ("code", "repo", "repository", "project", "bug", "test", "architecture", "improve", "refactor", "check karo", "python")):
            domains.append("coding")
        if any(k in q for k in ("data", "dataset", "benchmark", "stat", "chart", "metrics", "csv", "json", "analyze numbers")):
            domains.append("data_analysis")
        if any(k in q for k in ("system", "cpu", "ram", "memory", "process", "disk", "health", "hardware", "service", "terminate", "launch", "open app")):
            domains.append("system")
        if any(k in q for k in ("research", "document", "docs", "readme", "knowledge", "summarize", "report", "batao")):
            domains.append("research")

        if not domains:
            domains = ["research", "coding"]
        return domains

    def _build_subtasks_for_objective(
        self,
        objective: str,
        domains: List[str],
        autonomy_level: int,
        custom_steps: Optional[List[Dict[str, Any]]] = None,
    ) -> List[AutonomousSubtask]:
        if custom_steps:
            subtasks: List[AutonomousSubtask] = []
            for idx, item in enumerate(custom_steps[: self.MAX_SUBTASKS]):
                sid = str(item.get("subtask_id") or f"S{idx + 1}")
                title = str(item.get("title") or f"Step {idx + 1}")
                desc = str(item.get("description") or title)
                agent = str(item.get("assigned_agent") or "research_agent")
                deps = [str(d) for d in item.get("dependencies", [])]
                req_lvl = int(item.get("autonomy_level", int(AutonomyLevel.READ_ONLY_TOOLS)))
                risk_str, is_irrev, risk_app = self.classify_task_risk(title, desc)
                needs_app = bool(item.get("requires_approval", False)) or is_irrev or risk_app or req_lvl >= int(AutonomyLevel.REVERSIBLE_OPS)
                if needs_app and req_lvl < int(AutonomyLevel.REVERSIBLE_OPS):
                    req_lvl = int(AutonomyLevel.REVERSIBLE_OPS)
                subtasks.append(
                    AutonomousSubtask(
                        subtask_id=sid,
                        title=title,
                        description=desc,
                        assigned_agent=agent,
                        dependencies=deps,
                        autonomy_level=req_lvl,
                        requires_approval=needs_app,
                        action_name=str(item.get("action_name") or "execute_step"),
                        input_data=dict(item.get("input_data") or {"objective": objective}),
                        status=AutonomousTaskStatus.READY.value if not deps else AutonomousTaskStatus.CREATED.value,
                        timeout_seconds=float(item.get("timeout_seconds", 20.0)),
                    )
                )
            return subtasks

        steps: List[AutonomousSubtask] = []
        q_low = objective.lower()

        # S1: Planning & Context Intake (Planning Agent)
        steps.append(
            AutonomousSubtask(
                subtask_id="S1",
                title="Objective Intake & Workspace Scope Validation",
                description=f"Decompose '{objective[:120]}' and gather relevant workspace/memory context.",
                assigned_agent="planning_agent",
                dependencies=[],
                autonomy_level=int(AutonomyLevel.ANALYSIS_RECOMMENDATION),
                requires_approval=False,
                action_name="scope_objective",
                input_data={"objective": objective, "domains": domains},
                status=AutonomousTaskStatus.READY.value,
                timeout_seconds=10.0,
            )
        )

        # Parallel Wave 2: Domain specialist inspection nodes (depend only on S1!)
        wave2_ids: List[str] = []
        idx = 2

        if "research" in domains:
            sid = f"S{idx}"
            idx += 1
            wave2_ids.append(sid)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Knowledge & Documentation Research",
                    description="Retrieve project documentation, architecture specs, and relevant knowledge memory.",
                    assigned_agent="research_agent",
                    dependencies=["S1"],
                    autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                    requires_approval=False,
                    action_name="research_project",
                    input_data={"objective": objective, "query": objective},
                    timeout_seconds=15.0,
                )
            )

        if "coding" in domains:
            sid = f"S{idx}"
            idx += 1
            wave2_ids.append(sid)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Repository Architecture & Source Code Analysis",
                    description="Inspect authorized repository topology, Git status, and AST quality indicators.",
                    assigned_agent="coding_agent",
                    dependencies=["S1"],
                    autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                    requires_approval=False,
                    action_name="analyze_repository",
                    input_data={"objective": objective, "run_tests": False},
                    timeout_seconds=20.0,
                )
            )

        if "cybersecurity" in domains:
            sid = f"S{idx}"
            idx += 1
            wave2_ids.append(sid)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Defensive Security Audit & Secret Scan",
                    description="Audit listening ports, scan authorized code for vulnerabilities/secrets, and assess posture.",
                    assigned_agent="cybersecurity_agent",
                    dependencies=["S1"],
                    autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                    requires_approval=False,
                    action_name="security_audit",
                    input_data={"objective": objective},
                    timeout_seconds=20.0,
                )
            )

        if "data_analysis" in domains:
            sid = f"S{idx}"
            idx += 1
            wave2_ids.append(sid)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Quantitative Dataset & Benchmark Analysis",
                    description="Compute statistical summaries, variance, outliers, and chart-ready series from local datasets.",
                    assigned_agent="data_analysis_agent",
                    dependencies=["S1"],
                    autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                    requires_approval=False,
                    action_name="analyze_datasets",
                    input_data={"objective": objective},
                    timeout_seconds=15.0,
                )
            )

        if "system" in domains:
            sid = f"S{idx}"
            idx += 1
            wave2_ids.append(sid)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Host Resource & Process Telemetry Audit",
                    description="Inspect CPU, RAM, storage, battery, network interfaces, and top processes.",
                    assigned_agent="system_agent",
                    dependencies=["S1"],
                    autonomy_level=int(AutonomyLevel.READ_ONLY_TOOLS),
                    requires_approval=False,
                    action_name="inspect_system",
                    input_data={"objective": objective},
                    timeout_seconds=15.0,
                )
            )

        # Optional approval-gated action step if objective requests mutating/test execution
        if any(k in q_low for k in ("run test", "execute test", "pytest", "launch ", "terminate ", "restart ", "delete ", "modify ", "fix code")):
            sid = f"S{idx}"
            idx += 1
            is_test = any(k in q_low for k in ("run test", "execute test", "pytest"))
            risk_str, is_irrev, risk_app = self.classify_task_risk(objective, objective)
            steps.append(
                AutonomousSubtask(
                    subtask_id=sid,
                    title="Execute Requested Scoped Operation" if not is_test else "Run Scoped Automated Test Verification",
                    description=f"Perform requested operation with explicit approval gate: '{objective[:100]}'",
                    assigned_agent="coding_agent" if is_test else "system_agent",
                    dependencies=list(wave2_ids),
                    autonomy_level=int(AutonomyLevel.REVERSIBLE_OPS if (is_test or not is_irrev) else AutonomyLevel.MULTI_STEP_CHECKPOINTS),
                    requires_approval=True,
                    action_name="run_scoped_tests" if is_test else "execute_approved_operation",
                    input_data={"objective": objective, "test_path": "tests/jarvis" if is_test else ""},
                    timeout_seconds=25.0,
                )
            )
            wave2_ids = [sid]

        # Final Verification & Independent Report Review Wave (Review Agent)
        review_sid = f"S{idx}"
        steps.append(
            AutonomousSubtask(
                subtask_id=review_sid,
                title="Independent Evidence Review & Technical Report Verification",
                description="Audit specialist findings for contradictions, missing evidence, and secret leaks before final output.",
                assigned_agent="review_agent",
                dependencies=list(wave2_ids) if wave2_ids else ["S1"],
                autonomy_level=int(AutonomyLevel.ANALYSIS_RECOMMENDATION),
                requires_approval=False,
                action_name="verify_task_outputs",
                input_data={"objective": objective},
                timeout_seconds=15.0,
            )
        )

        return steps[: self.MAX_SUBTASKS]

    def _compute_waves(self, subtasks: List[AutonomousSubtask]) -> Tuple[List[str], List[List[str]], bool]:
        """Compute topological order and parallel execution waves cleanly."""
        plan_nodes = [
            PlanTask(
                id=s.subtask_id,
                title=s.title,
                description=s.description,
                dependencies=list(s.dependencies),
            )
            for s in subtasks
        ]
        order, has_cycles = self.topological_sort(plan_nodes)

        depth_map: Dict[str, int] = {}
        node_map = {s.subtask_id: s for s in subtasks}
        for sid in order:
            s = node_map[sid]
            valid_deps = [d for d in s.dependencies if d in depth_map]
            depth_map[sid] = (max(depth_map[d] for d in valid_deps) + 1) if valid_deps else 0
            s.parallel_group = depth_map[sid]

        max_depth = max(depth_map.values(), default=0)
        waves: List[List[str]] = [[] for _ in range(max_depth + 1)]
        for sid in order:
            waves[depth_map[sid]].append(sid)

        return order, [w for w in waves if w], has_cycles

    def create_autonomous_plan(
        self,
        objective: str,
        autonomy_level: int = int(AutonomyLevel.READ_ONLY_TOOLS),
        custom_steps: Optional[List[Dict[str, Any]]] = None,
        deadline_seconds: Optional[float] = None,
    ) -> AutonomousTaskPlan:
        """
        Produce a validated, dependency-ordered AutonomousTaskPlan marked as PROPOSED_PLAN.
        """
        if not objective or not objective.strip():
            raise ValueError("Task objective cannot be empty.")

        domains = self.detect_objective_domains(objective)
        subtasks = self._build_subtasks_for_objective(objective, domains, autonomy_level, custom_steps)
        order, waves, has_cycles = self._compute_waves(subtasks)

        requires_app = any(s.requires_approval or s.autonomy_level >= int(AutonomyLevel.REVERSIBLE_OPS) for s in subtasks)
        est_duration = round(sum(min(6.0, s.timeout_seconds * 0.25) for s in subtasks), 2)
        if deadline_seconds and est_duration > deadline_seconds:
            est_duration = round(deadline_seconds, 2)

        est_ram_mb = 45 + (len(waves) * 18)
        alternatives = [
            {
                "title": "Read-Only Audit First (Safest)",
                "description": "Execute read-only research, AST, security, and dataset analysis before requesting any action approvals.",
                "autonomy_level": int(AutonomyLevel.READ_ONLY_TOOLS),
                "risk": "MINIMAL",
            },
            {
                "title": "Checkpoint-Gated Full Workflow",
                "description": "Pause cleanly at mutating/test checkpoints and proceed step-by-step upon explicit operator approval.",
                "autonomy_level": int(AutonomyLevel.MULTI_STEP_CHECKPOINTS),
                "risk": "CONTROLLED",
            },
        ]

        summary = (
            f"PROPOSED PLAN ({len(subtasks)} subtasks across {len(waves)} wave(s)): "
            f"domains={', '.join(domains)}. Cycle detected={has_cycles}. "
            f"Approval checkpoints required={sum(1 for s in subtasks if s.requires_approval)}."
        )

        return AutonomousTaskPlan(
            plan_id=f"plan_{uuid.uuid4().hex[:10]}",
            objective=objective.strip(),
            plan_state="PROPOSED_PLAN",
            autonomy_level=int(autonomy_level),
            subtasks=subtasks,
            execution_order=order,
            parallel_waves=waves,
            has_cycles=has_cycles,
            estimated_cpu_load="LOW-MODERATE (<=2 concurrent threads for CPU efficiency)",
            estimated_ram_mb=est_ram_mb,
            estimated_duration_seconds=est_duration,
            alternative_plans=alternatives,
            requires_approval=requires_app,
            summary=summary,
        )
