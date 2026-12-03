"""
404 FOUNDERS — Phase 14 Multi-Agent Orchestrator & Task Execution Engine
Coordinates task planning, wave scheduling (parallel independent subtasks +
dependency synchronization), bounded CPU concurrency, human approval checkpoints,
safe retries, timeouts, cooperative cancellation, ReviewAgent verification,
and full SQLite persistence.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from agent.execution.agents import AgentRegistry
from agent.execution.memory_bridge import AutonomousMemoryBridge
from agent.execution.models import (
    AgentExecutionOutcome,
    AgentMessage,
    AutonomousSubtask,
    AutonomousTaskPlan,
    AutonomousTaskRecord,
    AutonomousTaskStatus,
    AutonomyLevel,
    MessageType,
    sanitize_untrusted_payload,
    utc_now_iso,
)
from agent.execution.permissions import AutonomousPermissionManager
from agent.execution.planner import AutonomousTaskPlanner
from core.exceptions import PermissionDeniedError, SecurityViolationError
from core.intelligence.central_router import CentralIntelligenceRouter
from database.connection import DatabaseManager
from personal_ai.controller import PersonalAIController


class AutonomousOrchestrator:
    """
    Central Phase 14 Multi-Agent Orchestration & Task Execution Engine.
    Tuned for local CPU hardware (Dell Latitude 5400 i5-8365U: max 2 concurrent workers).
    """

    MAX_CONCURRENT_AGENTS = 2
    _instance: Optional["AutonomousOrchestrator"] = None

    def __init__(
        self,
        db_manager: Optional[DatabaseManager] = None,
        controller: Optional[PersonalAIController] = None,
        central_router: Optional[CentralIntelligenceRouter] = None,
    ) -> None:
        self.db = db_manager or DatabaseManager.get_instance()
        self.controller = controller or PersonalAIController()
        self.router = central_router or CentralIntelligenceRouter()
        self.memory_bridge = AutonomousMemoryBridge(self.db)
        self.planner = AutonomousTaskPlanner()
        self.permissions = AutonomousPermissionManager(
            db_manager=self.db,
            approval_manager=self.controller.approval_mgr,
            emergency_controller=self.controller.emergency_ctrl,
        )
        self.registry = AgentRegistry(
            db_manager=self.db,
            controller=self.controller,
            central_router=self.router,
            memory_bridge=self.memory_bridge,
        )
        self._tasks: Dict[str, AutonomousTaskRecord] = {}
        self._cancel_events: Dict[str, threading.Event] = {}
        self._executor = ThreadPoolExecutor(max_workers=self.MAX_CONCURRENT_AGENTS, thread_name_prefix="founders_agent")
        self._lock = threading.RLock()
        self._event_listeners: List[Callable[[Dict[str, Any]], None]] = []

        self._load_persisted_tasks()

    @classmethod
    def get_instance(
        cls,
        db_manager: Optional[DatabaseManager] = None,
        controller: Optional[PersonalAIController] = None,
        central_router: Optional[CentralIntelligenceRouter] = None,
    ) -> "AutonomousOrchestrator":
        if cls._instance is None:
            cls._instance = cls(
                db_manager=db_manager,
                controller=controller,
                central_router=central_router,
            )
        return cls._instance

    # -------------------------------------------------------------------------
    # Event Publishing (for WebSocket / UI / JARVIS subscribers)
    # -------------------------------------------------------------------------

    def register_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb not in self._event_listeners:
                self._event_listeners.append(cb)

    def unregister_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb in self._event_listeners:
                self._event_listeners.remove(cb)

    def _emit_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        evt = {"type": event_type, "timestamp": utc_now_iso(), **payload}
        for cb in list(self._event_listeners):
            try:
                cb(evt)
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # SQLite Recovery & Persistence
    # -------------------------------------------------------------------------

    def _load_persisted_tasks(self) -> None:
        """Load task state from SQLite on boot and safely mark stale interrupted RUNNING jobs."""
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT task_id, user_id, session_id, objective, status, autonomy_level,
                       requires_approval, plan_json, final_report_json, verification_json,
                       error_message, retry_count, trace_id, created_at, started_at, completed_at, updated_at
                FROM autonomous_tasks ORDER BY created_at DESC LIMIT 100
                """
            )
            rows = cur.fetchall()

            for r in rows:
                (
                    tid, uid, sid, obj, status, auto_lvl, req_app, plan_raw,
                    report_raw, ver_raw, err, retries, trace_id, c_at, s_at, comp_at, u_at
                ) = r
                # Recover stale active states cleanly on process restart
                recovered_err = err
                if status in (AutonomousTaskStatus.RUNNING.value, AutonomousTaskStatus.PLANNING.value, AutonomousTaskStatus.VERIFYING.value):
                    status = AutonomousTaskStatus.BLOCKED.value
                    recovered_err = recovered_err or "Process restarted during active task execution."
                    cur.execute(
                        "UPDATE autonomous_tasks SET status = ?, error_message = ?, updated_at = ? WHERE task_id = ?",
                        (status, recovered_err, utc_now_iso(), tid),
                    )

                plan_dict = json.loads(plan_raw)
                subtasks = [AutonomousSubtask(**s) for s in plan_dict.get("subtasks", [])]
                plan_obj = AutonomousTaskPlan(
                    plan_id=plan_dict.get("plan_id", f"plan_{tid}"),
                    objective=plan_dict.get("objective", obj),
                    plan_state=plan_dict.get("plan_state", "PROPOSED_PLAN"),
                    autonomy_level=int(plan_dict.get("autonomy_level", auto_lvl)),
                    subtasks=subtasks,
                    execution_order=list(plan_dict.get("execution_order", [])),
                    parallel_waves=list(plan_dict.get("parallel_waves", [])),
                    has_cycles=bool(plan_dict.get("has_cycles", False)),
                    estimated_cpu_load=plan_dict.get("estimated_cpu_load", "LOW-MODERATE"),
                    estimated_ram_mb=int(plan_dict.get("estimated_ram_mb", 64)),
                    estimated_duration_seconds=float(plan_dict.get("estimated_duration_seconds", 10.0)),
                    alternative_plans=list(plan_dict.get("alternative_plans", [])),
                    requires_approval=bool(plan_dict.get("requires_approval", bool(req_app))),
                    summary=plan_dict.get("summary", ""),
                    created_at=plan_dict.get("created_at", c_at),
                )
                self._tasks[tid] = AutonomousTaskRecord(
                    task_id=tid,
                    user_id=uid,
                    session_id=sid,
                    objective=obj,
                    status=status,
                    autonomy_level=int(auto_lvl),
                    requires_approval=bool(req_app),
                    trace_id=trace_id,
                    plan=plan_obj,
                    final_report=json.loads(report_raw) if report_raw else None,
                    verification_result=json.loads(ver_raw) if ver_raw else None,
                    error_message=recovered_err,
                    retry_count=int(retries or 0),
                    created_at=c_at,
                    started_at=s_at,
                    completed_at=comp_at,
                    updated_at=u_at,
                )

    def _persist_task(self, task: AutonomousTaskRecord) -> None:
        task.updated_at = utc_now_iso()
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO autonomous_tasks (
                    task_id, user_id, session_id, objective, status, autonomy_level,
                    requires_approval, plan_json, dependencies_json, final_report_json,
                    verification_json, error_message, retry_count, trace_id,
                    created_at, started_at, completed_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status = excluded.status,
                    autonomy_level = excluded.autonomy_level,
                    requires_approval = excluded.requires_approval,
                    plan_json = excluded.plan_json,
                    dependencies_json = excluded.dependencies_json,
                    final_report_json = excluded.final_report_json,
                    verification_json = excluded.verification_json,
                    error_message = excluded.error_message,
                    retry_count = excluded.retry_count,
                    started_at = excluded.started_at,
                    completed_at = excluded.completed_at,
                    updated_at = excluded.updated_at
                """,
                (
                    task.task_id,
                    task.user_id,
                    task.session_id,
                    task.objective,
                    task.status,
                    int(task.autonomy_level),
                    1 if task.requires_approval else 0,
                    json.dumps(task.plan.to_dict()),
                    json.dumps(task.plan.parallel_waves),
                    json.dumps(task.final_report) if task.final_report is not None else None,
                    json.dumps(task.verification_result) if task.verification_result is not None else None,
                    task.error_message,
                    task.retry_count,
                    task.trace_id,
                    task.created_at,
                    task.started_at,
                    task.completed_at,
                    task.updated_at,
                ),
            )
            for s in task.plan.subtasks:
                db_sub_id = f"{task.task_id}__{s.subtask_id}"
                cur.execute(
                    """
                    INSERT INTO autonomous_subtasks (
                        subtask_id, task_id, title, description, assigned_agent, status,
                        dependencies_json, autonomy_level, requires_approval, approval_id,
                        input_json, output_json, error_message, retry_count, max_retries,
                        timeout_seconds, started_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(subtask_id) DO UPDATE SET
                        status = excluded.status,
                        approval_id = excluded.approval_id,
                        output_json = excluded.output_json,
                        error_message = excluded.error_message,
                        retry_count = excluded.retry_count,
                        started_at = excluded.started_at,
                        completed_at = excluded.completed_at
                    """,
                    (
                        db_sub_id,
                        task.task_id,
                        s.title,
                        s.description,
                        s.assigned_agent,
                        s.status,
                        json.dumps(s.dependencies),
                        int(s.autonomy_level),
                        1 if s.requires_approval else 0,
                        s.approval_id,
                        json.dumps(sanitize_untrusted_payload(s.input_data)),
                        json.dumps(s.output_data) if s.output_data is not None else None,
                        s.error_message,
                        s.retry_count,
                        s.max_retries,
                        s.timeout_seconds,
                        s.started_at,
                        s.completed_at,
                    ),
                )

    def _record_message(self, msg: AgentMessage) -> None:
        with self.db.get_connection() as conn:
            conn.cursor().execute(
                """
                INSERT INTO autonomous_messages (
                    message_id, task_id, subtask_id, sender_agent, recipient_agent,
                    message_type, trace_id, payload_json, is_untrusted, validated, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg.message_id,
                    msg.task_id,
                    msg.subtask_id,
                    msg.sender_agent,
                    msg.recipient_agent,
                    msg.message_type.value,
                    msg.trace_id,
                    json.dumps(msg.payload),
                    1 if msg.is_untrusted_content else 0,
                    1 if msg.validated else 0,
                    msg.timestamp,
                ),
            )
        self._emit_event("agent_message", msg.to_dict())

    # -------------------------------------------------------------------------
    # Public Lifecycle Methods
    # -------------------------------------------------------------------------

    def propose_plan(
        self,
        objective: str,
        autonomy_level: Optional[int] = None,
        custom_steps: Optional[List[Dict[str, Any]]] = None,
        deadline_seconds: Optional[float] = None,
    ) -> AutonomousTaskPlan:
        lvl = self.permissions.active_autonomy_level if autonomy_level is None else max(0, min(4, int(autonomy_level)))
        return self.planner.create_autonomous_plan(
            objective=objective,
            autonomy_level=lvl,
            custom_steps=custom_steps,
            deadline_seconds=deadline_seconds,
        )

    def create_task(
        self,
        objective: str,
        user_id: str = "USR-operator",
        session_id: Optional[str] = None,
        autonomy_level: Optional[int] = None,
        custom_steps: Optional[List[Dict[str, Any]]] = None,
        auto_execute: bool = False,
    ) -> AutonomousTaskRecord:
        self.permissions.emergency_ctrl.assert_not_shutdown()

        lvl = self.permissions.active_autonomy_level if autonomy_level is None else max(0, min(4, int(autonomy_level)))
        plan = self.propose_plan(objective=objective, autonomy_level=lvl, custom_steps=custom_steps)
        task_id = f"task_{uuid.uuid4().hex[:10]}"
        trace_id = f"tr_{uuid.uuid4().hex[:12]}"

        record = AutonomousTaskRecord(
            task_id=task_id,
            user_id=user_id,
            session_id=session_id,
            objective=objective.strip(),
            status=AutonomousTaskStatus.CREATED.value,
            autonomy_level=lvl,
            requires_approval=False,
            trace_id=trace_id,
            plan=plan,
        )
        with self._lock:
            self._tasks[task_id] = record
            self._cancel_events[task_id] = threading.Event()
        # Persist parent task row BEFORE inserting autonomous_approvals FK children
        self._persist_task(record)

        # Register action-bound approval requests where required
        requires_any_approval = False
        for s in plan.subtasks:
            if s.requires_approval or s.autonomy_level >= int(AutonomyLevel.REVERSIBLE_OPS):
                requires_any_approval = True
                self.permissions.create_approval_request(
                    task_id=task_id,
                    subtask=s,
                    action_summary=f"{s.title} [{s.assigned_agent}.{s.action_name}]",
                )

        if requires_any_approval:
            record.requires_approval = True
            self._persist_task(record)

        self._emit_event("task_created", {"task": record.to_dict()})

        if auto_execute:
            return self.execute_task(task_id)
        return record

    def execute_task(self, task_id: str) -> AutonomousTaskRecord:
        task = self.get_task(task_id)
        if not task:
            raise KeyError(f"Task '{task_id}' not found.")
        if task.status in (AutonomousTaskStatus.CANCELLED.value, AutonomousTaskStatus.COMPLETED.value):
            return task

        self.permissions.emergency_ctrl.assert_not_shutdown()

        if task.autonomy_level == int(AutonomyLevel.OBSERVATION_ONLY) or self.permissions.active_autonomy_level == int(AutonomyLevel.OBSERVATION_ONLY):
            raise PermissionDeniedError(
                tool_name="orchestrator.execute_task",
                required_tier="AutonomyLevel >= 1",
                active_tier="AutonomyLevel 0 (Observation Only)",
            )

        cancel_evt = self._cancel_events.setdefault(task_id, threading.Event())
        cancel_evt.clear()

        task.status = AutonomousTaskStatus.RUNNING.value
        task.plan.plan_state = "EXECUTING"
        if not task.started_at:
            task.started_at = utc_now_iso()
        self._persist_task(task)
        self._emit_event("task_updated", {"task_id": task.task_id, "status": task.status})

        memory_context = self.memory_bridge.retrieve_task_context(task.user_id, task.objective)
        subtask_results: Dict[str, Dict[str, Any]] = {
            s.subtask_id: s.output_data for s in task.plan.subtasks if s.output_data is not None and s.status == AutonomousTaskStatus.COMPLETED.value
        }
        subtask_map = {s.subtask_id: s for s in task.plan.subtasks}

        paused_for_approval = False
        execution_failed = False

        for wave in task.plan.parallel_waves:
            if cancel_evt.is_set() or self.permissions.emergency_ctrl.is_shutdown:
                task.status = AutonomousTaskStatus.CANCELLED.value if cancel_evt.is_set() else AutonomousTaskStatus.BLOCKED.value
                self._persist_task(task)
                self._emit_event("task_updated", {"task_id": task.task_id, "status": task.status})
                return task

            # Filter runnable subtasks in this wave
            runnable: List[AutonomousSubtask] = []
            for sid in wave:
                sub = subtask_map[sid]
                if sub.status == AutonomousTaskStatus.COMPLETED.value:
                    continue

                # Check upstream dependencies
                unmet = [d for d in sub.dependencies if subtask_map.get(d) and subtask_map[d].status != AutonomousTaskStatus.COMPLETED.value]
                if unmet:
                    sub.status = AutonomousTaskStatus.BLOCKED.value
                    sub.error_message = f"Blocked by incomplete dependencies: {unmet}"
                    execution_failed = True
                    continue

                # Check approval checkpoint cleanly before dispatch
                if (sub.requires_approval or sub.autonomy_level >= int(AutonomyLevel.REVERSIBLE_OPS)) and not sub.approval_granted:
                    sub.status = AutonomousTaskStatus.WAITING_FOR_APPROVAL.value
                    paused_for_approval = True
                    self._record_message(AgentMessage.create(
                        task_id=task.task_id,
                        subtask_id=sub.subtask_id,
                        sender_agent="orchestrator",
                        recipient_agent="operator",
                        message_type=MessageType.APPROVAL_REQUEST,
                        trace_id=task.trace_id,
                        payload={
                            "approval_id": sub.approval_id,
                            "agent_id": sub.assigned_agent,
                            "action_name": sub.action_name,
                            "title": sub.title,
                        },
                    ))
                    continue

                runnable.append(sub)

            if paused_for_approval:
                break

            if runnable:
                # Run independent wave nodes concurrently (bounded by MAX_CONCURRENT_AGENTS=2)
                futures = []
                for sub in runnable:
                    futures.append((sub, self._executor.submit(self._run_single_subtask, task, sub, memory_context, subtask_results, cancel_evt)))

                for sub, fut in futures:
                    try:
                        outcome = fut.result(timeout=max(2.0, sub.timeout_seconds + 2.0))
                        if outcome.success:
                            sub.status = AutonomousTaskStatus.COMPLETED.value
                            sub.output_data = outcome.to_dict()
                            subtask_results[sub.subtask_id] = outcome.to_dict()
                            sub.error_message = None
                        else:
                            sub.status = AutonomousTaskStatus.FAILED.value
                            sub.error_message = outcome.error or outcome.summary
                            sub.output_data = outcome.to_dict()
                            execution_failed = True
                    except FuturesTimeoutError:
                        sub.status = AutonomousTaskStatus.FAILED.value
                        sub.error_message = f"Subtask timed out after {sub.timeout_seconds}s."
                        execution_failed = True
                    except Exception as exc:
                        sub.status = AutonomousTaskStatus.FAILED.value
                        sub.error_message = str(exc)
                        execution_failed = True
                    sub.completed_at = utc_now_iso()
                    self._persist_task(task)
                    self._emit_event("subtask_updated", {"task_id": task.task_id, "subtask": sub.to_dict()})

                if execution_failed:
                    break

        if paused_for_approval:
            task.status = AutonomousTaskStatus.WAITING_FOR_APPROVAL.value
            self._persist_task(task)
            self._emit_event("task_updated", {"task_id": task.task_id, "status": task.status})
            return task

        if cancel_evt.is_set():
            task.status = AutonomousTaskStatus.CANCELLED.value
            self._persist_task(task)
            return task

        # Evaluate ReviewAgent outcome & assemble final report
        review_sub = next((s for s in task.plan.subtasks if s.assigned_agent == "review_agent"), None)
        review_out = review_sub.output_data if review_sub else None
        verified = bool(review_out and review_out.get("data", {}).get("verified", False))

        task.verification_result = review_out
        if execution_failed:
            task.status = AutonomousTaskStatus.FAILED.value
            task.plan.plan_state = "EXECUTED"
            failed_msgs = [f"{s.subtask_id}: {s.error_message}" for s in task.plan.subtasks if s.status == AutonomousTaskStatus.FAILED.value]
            task.error_message = "; ".join(failed_msgs) or "One or more subtasks failed."
        else:
            task.status = AutonomousTaskStatus.COMPLETED.value
            task.plan.plan_state = "EXECUTED"
            task.completed_at = utc_now_iso()

        report = self._compile_final_report(task, subtask_results, verified)
        task.final_report = report
        self._persist_task(task)
        self._emit_event("task_completed", {"task_id": task.task_id, "status": task.status, "verified": verified})

        self.memory_bridge.record_task_outcome(
            user_id=task.user_id,
            task_id=task.task_id,
            objective=task.objective,
            summary=report.get("executive_summary", ""),
            verified_by_review=verified,
            session_id=task.session_id,
        )
        return task

    def _run_single_subtask(
        self,
        task: AutonomousTaskRecord,
        sub: AutonomousSubtask,
        memory_context: Dict[str, Any],
        subtask_results: Dict[str, Dict[str, Any]],
        cancel_evt: threading.Event,
    ) -> AgentExecutionOutcome:
        agent = self.registry.get(sub.assigned_agent)
        if not agent:
            return AgentExecutionOutcome(
                agent_id=sub.assigned_agent,
                subtask_id=sub.subtask_id,
                success=False,
                summary=f"Unknown specialized agent '{sub.assigned_agent}'.",
                data={},
                error="AGENT_NOT_FOUND",
            )

        # Strict security + permission check BEFORE dispatch
        try:
            self.permissions.assert_safe_execution(
                task_id=task.task_id,
                subtask=sub,
                task_autonomy_level=task.autonomy_level,
                agent_max_autonomy=agent.spec.max_autonomy_level,
            )
        except (PermissionDeniedError, SecurityViolationError) as sec_err:
            self._record_message(AgentMessage.create(
                task_id=task.task_id,
                subtask_id=sub.subtask_id,
                sender_agent="permission_guard",
                recipient_agent=sub.assigned_agent,
                message_type=MessageType.ERROR,
                trace_id=task.trace_id,
                payload={"error": str(sec_err), "blocked_by_security": True},
            ))
            return AgentExecutionOutcome(
                agent_id=sub.assigned_agent,
                subtask_id=sub.subtask_id,
                success=False,
                summary=f"Permission guard blocked execution: {sec_err}",
                data={},
                error=str(sec_err),
            )

        sub.status = AutonomousTaskStatus.RUNNING.value if sub.assigned_agent != "review_agent" else AutonomousTaskStatus.VERIFYING.value
        sub.started_at = utc_now_iso()
        self._persist_task(task)
        self._emit_event("subtask_updated", {"task_id": task.task_id, "subtask": sub.to_dict()})

        self._record_message(AgentMessage.create(
            task_id=task.task_id,
            subtask_id=sub.subtask_id,
            sender_agent="orchestrator",
            recipient_agent=sub.assigned_agent,
            message_type=MessageType.TASK_ASSIGNMENT,
            trace_id=task.trace_id,
            payload={"title": sub.title, "action": sub.action_name, "autonomy_level": sub.autonomy_level},
        ))

        max_attempts = max(1, min(3, sub.max_retries + 1))
        last_outcome: Optional[AgentExecutionOutcome] = None

        for attempt in range(max_attempts):
            if cancel_evt.is_set() or self.permissions.emergency_ctrl.is_shutdown:
                break
            ctx = {
                "memory_context": memory_context,
                "subtask_results": dict(subtask_results),
            }
            outcome = agent.run(sub, context=ctx, cancel_event=cancel_evt)
            self.registry.persist_agent_state(agent.spec.agent_id)
            last_outcome = outcome

            if outcome.success:
                self._record_message(AgentMessage.create(
                    task_id=task.task_id,
                    subtask_id=sub.subtask_id,
                    sender_agent=sub.assigned_agent,
                    recipient_agent="orchestrator",
                    message_type=MessageType.VERIFICATION if sub.assigned_agent == "review_agent" else MessageType.RESULT,
                    trace_id=task.trace_id,
                    payload={"summary": outcome.summary, "evidence_count": len(outcome.evidence), "uncertainties": outcome.uncertainties},
                    is_untrusted_content=outcome.is_untrusted_data,
                ))
                return outcome

            if attempt < max_attempts - 1 and outcome.error not in ("AGENT_DISABLED", "CANCELLED"):
                sub.retry_count += 1
                task.retry_count += 1
                time.sleep(0.05)

        assert last_outcome is not None
        self._record_message(AgentMessage.create(
            task_id=task.task_id,
            subtask_id=sub.subtask_id,
            sender_agent=sub.assigned_agent,
            recipient_agent="orchestrator",
            message_type=MessageType.ERROR,
            trace_id=task.trace_id,
            payload={"error": last_outcome.error or last_outcome.summary},
        ))
        return last_outcome

    def _compile_final_report(
        self,
        task: AutonomousTaskRecord,
        subtask_results: Dict[str, Dict[str, Any]],
        verified: bool,
    ) -> Dict[str, Any]:
        highlights: List[str] = []
        recommendations: List[str] = []
        uncertainties: List[str] = []
        evidence_all: List[str] = []

        for s in task.plan.subtasks:
            out = subtask_results.get(s.subtask_id)
            if not out:
                continue
            highlights.append(f"[{s.subtask_id} • {s.assigned_agent}] {out.get('summary', '')}")
            evidence_all.extend(out.get("evidence") or [])
            uncertainties.extend(out.get("uncertainties") or [])
            data = out.get("data") or {}
            if "posture" in data and isinstance(data["posture"], dict):
                recommendations.extend(data["posture"].get("recommendations") or [])
            for rep in data.get("ast_reports", []):
                if isinstance(rep, dict):
                    recommendations.extend(rep.get("suggestions") or [])

        return {
            "task_id": task.task_id,
            "objective": task.objective,
            "status": task.status,
            "verified_by_review_agent": verified,
            "agents_involved": sorted({s.assigned_agent for s in task.plan.subtasks}),
            "executive_summary": (
                f"Completed '{task.objective}' using {len(task.plan.subtasks)} orchestrated step(s). "
                f"Review verification={'PASSED' if verified else 'FLAGGED'}."
            ),
            "highlights": highlights,
            "recommendations": list(dict.fromkeys(recommendations))[:8],
            "uncertainties": list(dict.fromkeys(uncertainties))[:8],
            "evidence_count": len(evidence_all),
            "generated_at": utc_now_iso(),
        }

    # -------------------------------------------------------------------------
    # Approvals, Cancellation, Queries & Status
    # -------------------------------------------------------------------------

    def decide_task_approval(
        self,
        task_id: str,
        approval_id: str,
        approved: bool,
        decided_by: str = "operator",
        reason: Optional[str] = None,
        resume_execution: bool = True,
    ) -> Dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise KeyError(f"Task '{task_id}' not found.")

        decision = self.permissions.decide_approval(
            approval_id=approval_id,
            approved=approved,
            decided_by=decided_by,
            reason=reason,
        )

        target_sub = next((s for s in task.plan.subtasks if s.approval_id == approval_id), None)
        if target_sub:
            target_sub.approval_granted = bool(approved)
            target_sub.status = AutonomousTaskStatus.READY.value if approved else AutonomousTaskStatus.BLOCKED.value
            self._record_message(AgentMessage.create(
                task_id=task.task_id,
                subtask_id=target_sub.subtask_id,
                sender_agent=decided_by,
                recipient_agent="orchestrator",
                message_type=MessageType.APPROVAL_DECISION,
                trace_id=task.trace_id,
                payload={"approval_id": approval_id, "approved": approved, "reason": reason or ""},
            ))

        if not approved:
            task.status = AutonomousTaskStatus.BLOCKED.value
            task.error_message = f"Checkpoint {approval_id} rejected by {decided_by}: {reason or 'denied'}"
            self._persist_task(task)
            self._emit_event("task_updated", {"task_id": task.task_id, "status": task.status})
            return {"decision": decision, "task": task.to_dict()}

        self._persist_task(task)
        if resume_execution:
            task = self.execute_task(task_id)
        return {"decision": decision, "task": task.to_dict()}

    def cancel_task(self, task_id: str, reason: str = "Cancelled by operator") -> AutonomousTaskRecord:
        task = self.get_task(task_id)
        if not task:
            raise KeyError(f"Task '{task_id}' not found.")
        if task_id in self._cancel_events:
            self._cancel_events[task_id].set()

        if task.status not in (AutonomousTaskStatus.COMPLETED.value, AutonomousTaskStatus.FAILED.value):
            task.status = AutonomousTaskStatus.CANCELLED.value
            task.error_message = reason
            for s in task.plan.subtasks:
                if s.status in (AutonomousTaskStatus.CREATED.value, AutonomousTaskStatus.READY.value, AutonomousTaskStatus.WAITING_FOR_APPROVAL.value, AutonomousTaskStatus.RUNNING.value):
                    s.status = AutonomousTaskStatus.CANCELLED.value
            self._record_message(AgentMessage.create(
                task_id=task.task_id,
                sender_agent="operator",
                recipient_agent="all_agents",
                message_type=MessageType.CANCELLATION,
                trace_id=task.trace_id,
                payload={"reason": reason},
            ))
            self._persist_task(task)
            self._emit_event("task_updated", {"task_id": task.task_id, "status": task.status})
        return task

    def emergency_stop(self, triggered_by: str = "operator", reason: str = "Phase 14 Global Emergency Stop") -> Dict[str, Any]:
        for evt in self._cancel_events.values():
            evt.set()
        emerg = self.permissions.emergency_ctrl.trigger_emergency_shutdown(triggered_by=triggered_by, reason=reason)
        for task in self._tasks.values():
            if task.status in (AutonomousTaskStatus.RUNNING.value, AutonomousTaskStatus.WAITING_FOR_APPROVAL.value, AutonomousTaskStatus.READY.value):
                task.status = AutonomousTaskStatus.BLOCKED.value
                task.error_message = f"Emergency stop active: {reason}"
                self._persist_task(task)
        self._emit_event("emergency_stop", {"triggered_by": triggered_by, "reason": reason})
        return {
            "emergency_active": emerg.is_active,
            "revoked_tickets_count": emerg.revoked_tickets_count,
            "reason": emerg.reason,
            "triggered_at": emerg.triggered_at,
        }

    def emergency_reset(self, authorized_by: str = "operator") -> Dict[str, Any]:
        res = self.permissions.emergency_ctrl.reset_shutdown(authorized_by=authorized_by)
        self._emit_event("emergency_reset", {"authorized_by": authorized_by})
        return {"emergency_active": res.is_active}

    def get_task(self, task_id: str) -> Optional[AutonomousTaskRecord]:
        return self._tasks.get(task_id)

    def list_tasks(self, limit: int = 50, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        tasks = list(self._tasks.values())
        if user_id:
            tasks = [t for t in tasks if t.user_id == user_id]
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return [t.to_dict() for t in tasks[:limit]]

    def get_task_messages(self, task_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT message_id, task_id, subtask_id, sender_agent, recipient_agent,
                       message_type, trace_id, payload_json, is_untrusted, validated, timestamp
                FROM autonomous_messages
                WHERE task_id = ?
                ORDER BY timestamp ASC LIMIT ?
                """,
                (task_id, limit),
            )
            rows = cur.fetchall()
        return [
            {
                "message_id": r[0],
                "task_id": r[1],
                "subtask_id": r[2],
                "sender_agent": r[3],
                "recipient_agent": r[4],
                "message_type": r[5],
                "trace_id": r[6],
                "payload": json.loads(r[7] or "{}"),
                "is_untrusted_content": bool(r[8]),
                "validated": bool(r[9]),
                "timestamp": r[10],
            }
            for r in rows
        ]

    def get_status(self) -> Dict[str, Any]:
        active_tasks = [t for t in self._tasks.values() if t.status in (AutonomousTaskStatus.RUNNING.value, AutonomousTaskStatus.WAITING_FOR_APPROVAL.value)]
        return {
            "orchestrator_ready": not self.permissions.emergency_ctrl.is_shutdown,
            "emergency_shutdown": self.permissions.emergency_ctrl.is_shutdown,
            "active_autonomy_level": self.permissions.active_autonomy_level,
            "max_concurrent_agents": self.MAX_CONCURRENT_AGENTS,
            "total_tasks": len(self._tasks),
            "active_tasks_count": len(active_tasks),
            "pending_approvals_count": len(self.permissions.list_pending_approvals()),
            "agents": self.registry.list_agents(),
        }
