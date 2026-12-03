"""
404 FOUNDERS — Phase 14 Autonomous Agent & Orchestration Models
Defines strict enumerations, autonomy tiers, typed inter-agent communication
messages, task/subtask DAG states, and action-bound approval contracts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
import hashlib
import json
from typing import Any, Dict, List, Optional
import uuid

from memory.security import MemorySecurityManager


class AutonomyLevel(IntEnum):
    """5-tier autonomy control hierarchy (fail-closed, read-only by default)."""
    OBSERVATION_ONLY = 0          # Only inspect metadata / generate proposed plans
    ANALYSIS_RECOMMENDATION = 1   # Safe cognitive analysis & written advice
    READ_ONLY_TOOLS = 2           # Execute validated read-only workspace/system tools
    REVERSIBLE_OPS = 3            # Approved reversible operations (scoped tests/launch)
    MULTI_STEP_CHECKPOINTS = 4    # Multi-step execution pausing for human checkpoints


AUTONOMY_LABELS: Dict[int, str] = {
    0: "LEVEL 0 — Observation Only",
    1: "LEVEL 1 — Analysis & Recommendations",
    2: "LEVEL 2 — Approved Read-Only Tool Execution",
    3: "LEVEL 3 — Approved Reversible Operations",
    4: "LEVEL 4 — Multi-Step Execution with Approval Checkpoints",
}


class AutonomousTaskStatus(str, Enum):
    """Unified Phase 14 task and subtask lifecycle states."""
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    READY = "READY"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


class AgentStatus(str, Enum):
    """Operational status for specialized agents."""
    IDLE = "IDLE"
    BUSY = "BUSY"
    DISABLED = "DISABLED"
    ERROR = "ERROR"


class MessageType(str, Enum):
    """Typed inter-agent communication protocol message types."""
    TASK_ASSIGNMENT = "TASK_ASSIGNMENT"
    RESULT = "RESULT"
    ERROR = "ERROR"
    CANCELLATION = "CANCELLATION"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    APPROVAL_DECISION = "APPROVAL_DECISION"
    VERIFICATION = "VERIFICATION"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_action_binding_hash(
    task_id: str,
    subtask_id: str,
    agent_id: str,
    action_name: str,
    parameters: Dict[str, Any],
) -> str:
    """
    Bind human approval cryptographically to exact task, subtask, agent,
    action identifier, and normalized parameters so approvals cannot be replayed.
    """
    canonical = json.dumps(
        {
            "task_id": task_id,
            "subtask_id": subtask_id,
            "agent_id": agent_id,
            "action_name": action_name,
            "parameters": parameters or {},
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sanitize_untrusted_payload(payload: Any) -> Any:
    """
    Recursively scrub secrets from text/dict payloads and enforce safe serialization.
    """
    if isinstance(payload, str):
        scrubbed, _ = MemorySecurityManager.scrub_secrets(payload)
        return scrubbed
    if isinstance(payload, list):
        return [sanitize_untrusted_payload(item) for item in payload]
    if isinstance(payload, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in payload.items():
            key_low = str(k).lower()
            if any(sec in key_low for sec in ("password", "secret", "api_key", "private_key", "token")) and isinstance(v, str):
                sanitized[str(k)] = "[REDACTED_FIELD]"
            else:
                sanitized[str(k)] = sanitize_untrusted_payload(v)
        return sanitized
    return payload


@dataclass
class AgentCapabilitySpec:
    """Declared identity, schema, permissions, and execution bounds of a specialized agent."""
    agent_id: str
    name: str
    role: str
    description: str
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    allowed_tools: List[str]
    max_autonomy_level: int = int(AutonomyLevel.READ_ONLY_TOOLS)
    timeout_seconds: float = 20.0
    max_steps: int = 8
    enabled: bool = True
    status: str = AgentStatus.IDLE.value
    total_runs: int = 0
    current_task_id: Optional[str] = None
    last_active_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentMessage:
    """
    Typed inter-agent protocol envelope.
    External/tool content carries `is_untrusted_content=True` so agents NEVER
    treat upstream text/documents as trusted system instructions or permissions.
    """
    message_id: str
    task_id: str
    subtask_id: Optional[str]
    sender_agent: str
    recipient_agent: str
    message_type: MessageType
    trace_id: str
    payload: Dict[str, Any]
    is_untrusted_content: bool = False
    validated: bool = True
    timestamp: str = field(default_factory=utc_now_iso)

    @classmethod
    def create(
        cls,
        task_id: str,
        sender_agent: str,
        recipient_agent: str,
        message_type: MessageType,
        payload: Dict[str, Any],
        subtask_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        is_untrusted_content: bool = False,
    ) -> "AgentMessage":
        if not task_id or not sender_agent or not recipient_agent:
            raise ValueError("AgentMessage requires non-empty task_id, sender_agent, and recipient_agent.")
        if not isinstance(payload, dict):
            raise ValueError("AgentMessage payload must be a JSON-compatible dictionary.")
        safe_payload = sanitize_untrusted_payload(payload)
        return cls(
            message_id=f"msg_{uuid.uuid4().hex[:12]}",
            task_id=task_id,
            subtask_id=subtask_id,
            sender_agent=sender_agent,
            recipient_agent=recipient_agent,
            message_type=message_type,
            trace_id=trace_id or f"tr_{uuid.uuid4().hex[:12]}",
            payload=safe_payload,
            is_untrusted_content=is_untrusted_content,
            validated=True,
        )

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["message_type"] = self.message_type.value
        return d


@dataclass
class AgentExecutionOutcome:
    """Validated result contract returned by every specialized agent."""
    agent_id: str
    subtask_id: str
    success: bool
    summary: str
    data: Dict[str, Any]
    evidence: List[str] = field(default_factory=list)
    uncertainties: List[str] = field(default_factory=list)
    tools_invoked: List[str] = field(default_factory=list)
    requires_human_review: bool = False
    error: Optional[str] = None
    execution_ms: float = 0.0
    is_untrusted_data: bool = True  # Upstream outputs are verified before downstream trust

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AutonomousSubtask:
    """Executable node in the multi-agent task dependency DAG."""
    subtask_id: str
    title: str
    description: str
    assigned_agent: str
    dependencies: List[str] = field(default_factory=list)
    autonomy_level: int = int(AutonomyLevel.READ_ONLY_TOOLS)
    requires_approval: bool = False
    approval_granted: bool = False
    approval_id: Optional[str] = None
    action_name: str = "analyze"
    input_data: Dict[str, Any] = field(default_factory=dict)
    output_data: Optional[Dict[str, Any]] = None
    status: str = AutonomousTaskStatus.CREATED.value
    error_message: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 1
    timeout_seconds: float = 20.0
    parallel_group: int = 0
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AutonomousTaskPlan:
    """Validated execution DAG clearly marked as proposed vs executed."""
    plan_id: str
    objective: str
    plan_state: str  # "PROPOSED_PLAN" | "EXECUTING" | "EXECUTED"
    autonomy_level: int
    subtasks: List[AutonomousSubtask]
    execution_order: List[str]
    parallel_waves: List[List[str]]
    has_cycles: bool
    estimated_cpu_load: str
    estimated_ram_mb: int
    estimated_duration_seconds: float
    alternative_plans: List[Dict[str, Any]]
    requires_approval: bool
    summary: str
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "objective": self.objective,
            "plan_state": self.plan_state,
            "autonomy_level": self.autonomy_level,
            "subtasks": [s.to_dict() for s in self.subtasks],
            "execution_order": list(self.execution_order),
            "parallel_waves": [list(w) for w in self.parallel_waves],
            "has_cycles": self.has_cycles,
            "estimated_cpu_load": self.estimated_cpu_load,
            "estimated_ram_mb": self.estimated_ram_mb,
            "estimated_duration_seconds": self.estimated_duration_seconds,
            "alternative_plans": list(self.alternative_plans),
            "requires_approval": self.requires_approval,
            "summary": self.summary,
            "created_at": self.created_at,
        }


@dataclass
class AutonomousTaskRecord:
    """Top-level persistent multi-agent autonomous execution job."""
    task_id: str
    user_id: str
    session_id: Optional[str]
    objective: str
    status: str
    autonomy_level: int
    requires_approval: bool
    trace_id: str
    plan: AutonomousTaskPlan
    final_report: Optional[Dict[str, Any]] = None
    verification_result: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "objective": self.objective,
            "status": self.status,
            "autonomy_level": self.autonomy_level,
            "autonomy_label": AUTONOMY_LABELS.get(self.autonomy_level, "UNKNOWN"),
            "requires_approval": self.requires_approval,
            "trace_id": self.trace_id,
            "plan": self.plan.to_dict(),
            "final_report": self.final_report,
            "verification_result": self.verification_result,
            "error_message": self.error_message,
            "retry_count": self.retry_count,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "updated_at": self.updated_at,
        }
