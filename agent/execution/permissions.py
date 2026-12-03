"""
404 FOUNDERS — Autonomous Permission, Autonomy Level & Approval Security Manager
Enforces strict 5-tier autonomy levels (LEVEL 0..4), cryptographic action-bound
approvals (no replay), prompt/shell sanitization, secret scrubbing, global kill-switch
checks, and tamper-evident hash-chained audit logs.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Dict, List, Optional
import uuid

from core.exceptions import PermissionDeniedError, SecurityViolationError
from database.connection import DatabaseManager
from personal_ai.emergency.kill_switch import EmergencyShutdownController
from personal_ai.permissions.approval_manager import ApprovalManager, CommandRiskTier
from security.sanitization import inspect_prompt_safety, validate_shell_command
from agent.execution.models import (
    AutonomyLevel,
    AutonomousSubtask,
    compute_action_binding_hash,
    sanitize_untrusted_payload,
    utc_now_iso,
)


class AutonomousPermissionManager:
    """
    Fail-closed permission & autonomy controller for Phase 14 autonomous agents.
    """

    def __init__(
        self,
        db_manager: Optional[DatabaseManager] = None,
        approval_manager: Optional[ApprovalManager] = None,
        emergency_controller: Optional[EmergencyShutdownController] = None,
        default_autonomy_level: int = int(AutonomyLevel.READ_ONLY_TOOLS),
    ) -> None:
        self.db = db_manager or DatabaseManager.get_instance()
        self.approval_mgr = approval_manager or ApprovalManager()
        self.emergency_ctrl = emergency_controller or EmergencyShutdownController(approval_manager=self.approval_mgr)
        self._active_autonomy_level: int = max(0, min(4, int(default_autonomy_level)))
        self._last_audit_hash: str = "GENESIS_404_FOUNDERS"

    @property
    def active_autonomy_level(self) -> int:
        return self._active_autonomy_level

    def set_autonomy_level(self, level: int) -> int:
        lvl = int(level)
        if lvl < 0 or lvl > 4:
            raise ValueError(f"Autonomy level must be between 0 and 4, received {level}.")
        self._active_autonomy_level = lvl
        return self._active_autonomy_level

    def assert_safe_execution(
        self,
        task_id: str,
        subtask: AutonomousSubtask,
        task_autonomy_level: int,
        agent_max_autonomy: int,
    ) -> None:
        """
        Verify before every subtask execution that:
        1. Global emergency stop is NOT active.
        2. Agent messages/inputs contain no prompt/shell injection.
        3. Requested subtask autonomy does NOT exceed task, agent, or global active ceiling.
        4. Any step requiring approval has a valid, action-bound APPROVED record matching exact hash.
        """
        self.emergency_ctrl.assert_not_shutdown()

        # Sanitize all string input parameters against injection
        for k, v in (subtask.input_data or {}).items():
            if isinstance(v, str):
                inspect_prompt_safety(v)
                if k in ("command", "cmd", "shell", "executable", "app_name"):
                    validate_shell_command(v)

        effective_ceiling = min(int(self._active_autonomy_level), int(task_autonomy_level), int(agent_max_autonomy))
        if int(subtask.autonomy_level) > effective_ceiling:
            raise PermissionDeniedError(
                tool_name=f"{subtask.assigned_agent}.{subtask.action_name}",
                required_tier=f"AutonomyLevel {subtask.autonomy_level}",
                active_tier=f"AutonomyLevel {effective_ceiling}",
            )

        if subtask.requires_approval or int(subtask.autonomy_level) >= int(AutonomyLevel.REVERSIBLE_OPS):
            if not subtask.approval_granted or not subtask.approval_id:
                raise PermissionDeniedError(
                    tool_name=f"{subtask.assigned_agent}.{subtask.action_name}",
                    required_tier="operator_approval_checkpoint",
                    active_tier="pending_approval",
                )
            self._verify_approval_binding(task_id=task_id, subtask=subtask)

    def _verify_approval_binding(self, task_id: str, subtask: AutonomousSubtask) -> None:
        """Verify stored SQLite approval record exists, is APPROVED, and matches exact action+params hash."""
        expected_hash = compute_action_binding_hash(
            task_id=task_id,
            subtask_id=subtask.subtask_id,
            agent_id=subtask.assigned_agent,
            action_name=subtask.action_name,
            parameters=subtask.input_data or {},
        )
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT status, action_hash, ticket_id
                FROM autonomous_approvals
                WHERE approval_id = ? AND task_id = ? AND subtask_id = ?
                """,
                (subtask.approval_id, task_id, subtask.subtask_id),
            )
            row = cursor.fetchone()
            if not row:
                raise SecurityViolationError(
                    f"Approval record '{subtask.approval_id}' not found for subtask '{subtask.subtask_id}'.",
                    required_tier="operator_approval",
                    active_tier="missing_approval",
                )
            status, action_hash, _ticket_id = row
            if status != "APPROVED":
                raise SecurityViolationError(
                    f"Approval '{subtask.approval_id}' is '{status}', cannot execute.",
                    required_tier="APPROVED",
                    active_tier=status,
                )
            if action_hash != expected_hash:
                raise SecurityViolationError(
                    "Approval action/parameter hash mismatch (approval replay or tampering blocked).",
                    required_tier="matching_action_hash",
                    active_tier="hash_mismatch",
                )

    def create_approval_request(
        self,
        task_id: str,
        subtask: AutonomousSubtask,
        action_summary: str,
    ) -> Dict[str, Any]:
        """Create a persistent, hash-bound approval request linked with Personal AI ApprovalManager."""
        approval_id = f"appr_{uuid.uuid4().hex[:10]}"
        action_hash = compute_action_binding_hash(
            task_id=task_id,
            subtask_id=subtask.subtask_id,
            agent_id=subtask.assigned_agent,
            action_name=subtask.action_name,
            parameters=subtask.input_data or {},
        )
        risk_map = {
            0: CommandRiskTier.READ_ONLY,
            1: CommandRiskTier.READ_ONLY,
            2: CommandRiskTier.LOW_RISK,
            3: CommandRiskTier.PRIVILEGED,
            4: CommandRiskTier.DESTRUCTIVE,
        }
        ticket = self.approval_mgr.create_ticket(
            tool_name=f"{subtask.assigned_agent}.{subtask.action_name}",
            action_summary=action_summary,
            risk_tier=risk_map.get(int(subtask.autonomy_level), CommandRiskTier.SENSITIVE),
            parameters={"task_id": task_id, "subtask_id": subtask.subtask_id, **sanitize_untrusted_payload(subtask.input_data or {})},
        )
        now = utc_now_iso()
        chain_input = f"{self._last_audit_hash}|{approval_id}|{action_hash}|{now}"
        chain_hash = hashlib.sha256(chain_input.encode("utf-8")).hexdigest()
        self._last_audit_hash = chain_hash

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO autonomous_approvals (
                    approval_id, task_id, subtask_id, agent_id, action_summary,
                    action_hash, autonomy_level, parameters_json, status,
                    ticket_id, audit_chain_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?)
                """,
                (
                    approval_id,
                    task_id,
                    subtask.subtask_id,
                    subtask.assigned_agent,
                    action_summary,
                    action_hash,
                    int(subtask.autonomy_level),
                    json.dumps(sanitize_untrusted_payload(subtask.input_data or {})),
                    ticket.ticket_id,
                    chain_hash,
                    now,
                ),
            )

        subtask.approval_id = approval_id
        return {
            "approval_id": approval_id,
            "ticket_id": ticket.ticket_id,
            "task_id": task_id,
            "subtask_id": subtask.subtask_id,
            "agent_id": subtask.assigned_agent,
            "action_summary": action_summary,
            "action_hash": action_hash,
            "autonomy_level": int(subtask.autonomy_level),
            "status": "PENDING",
            "created_at": now,
        }

    def decide_approval(
        self,
        approval_id: str,
        approved: bool,
        decided_by: str = "operator",
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Approve or reject a specific action-bound subtask checkpoint."""
        now = utc_now_iso()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT task_id, subtask_id, ticket_id, status, action_hash FROM autonomous_approvals WHERE approval_id = ?",
                (approval_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise KeyError(f"Approval request '{approval_id}' not found.")
            task_id, subtask_id, ticket_id, current_status, action_hash = row
            if current_status != "PENDING":
                raise SecurityViolationError(
                    f"Approval '{approval_id}' has already been decided ({current_status}). Replay prohibited.",
                    required_tier="PENDING",
                    active_tier=current_status,
                )

            new_status = "APPROVED" if approved else "REJECTED"
            if ticket_id:
                try:
                    self.approval_mgr.decide_ticket(
                        ticket_id=ticket_id,
                        approved=approved,
                        decided_by=decided_by,
                        reason=reason or new_status,
                    )
                except Exception:
                    pass

            chain_hash = hashlib.sha256(
                f"{self._last_audit_hash}|{approval_id}|{new_status}|{decided_by}|{now}".encode("utf-8")
            ).hexdigest()
            self._last_audit_hash = chain_hash

            cursor.execute(
                """
                UPDATE autonomous_approvals
                SET status = ?, decided_by = ?, decision_reason = ?, decided_at = ?, audit_chain_hash = ?
                WHERE approval_id = ?
                """,
                (new_status, decided_by, reason or "", now, chain_hash, approval_id),
            )
            cursor.execute(
                "UPDATE autonomous_subtasks SET status = ? WHERE (subtask_id = ? OR subtask_id = ?) AND task_id = ?",
                ("READY" if approved else "BLOCKED", subtask_id, f"{task_id}__{subtask_id}", task_id),
            )

        return {
            "approval_id": approval_id,
            "task_id": task_id,
            "subtask_id": subtask_id,
            "status": new_status,
            "decided_by": decided_by,
            "decision_reason": reason or "",
            "action_hash": action_hash,
            "decided_at": now,
        }

    def list_pending_approvals(self, task_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if task_id:
                cursor.execute(
                    """
                    SELECT approval_id, task_id, subtask_id, agent_id, action_summary,
                           action_hash, autonomy_level, parameters_json, status, ticket_id, created_at
                    FROM autonomous_approvals WHERE status = 'PENDING' AND task_id = ?
                    ORDER BY created_at DESC
                    """,
                    (task_id,),
                )
            else:
                cursor.execute(
                    """
                    SELECT approval_id, task_id, subtask_id, agent_id, action_summary,
                           action_hash, autonomy_level, parameters_json, status, ticket_id, created_at
                    FROM autonomous_approvals WHERE status = 'PENDING'
                    ORDER BY created_at DESC
                    """
                )
            rows = cursor.fetchall()
        return [
            {
                "approval_id": r[0],
                "task_id": r[1],
                "subtask_id": r[2],
                "agent_id": r[3],
                "action_summary": r[4],
                "action_hash": r[5],
                "autonomy_level": r[6],
                "parameters": json.loads(r[7] or "{}"),
                "status": r[8],
                "ticket_id": r[9],
                "created_at": r[10],
            }
            for r in rows
        ]
