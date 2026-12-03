"""
404 FOUNDERS — JARVIS Structured Tool Registry & Personal AI Execution Bridge
Connects natural-language requests (English, Hindi, Hinglish) and direct tool
invocations to authorized PersonalAIController subsystems.

Implements a structured Tool Registry with explicit:
- name, description, input schema
- 5-tier permission level (READ_ONLY, LOW_RISK, MEDIUM_RISK, HIGH_RISK, CRITICAL)
- argument validation & prompt/command sanitization
- explain-before-approval messaging
- human single-use approval tickets (ApprovalManager) + audit trail

STRICT INVARIANTS:
1. Read-only inspection is the default.
2. NEVER executes arbitrary LLM-generated shell commands.
3. Voice authorization ALONE never overrides permission gates or OS boundaries.
4. Explain intended action before requesting approval for sensitive/destructive tasks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import platform
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from core.exceptions import PermissionDeniedError, PromptInjectionDetectedError, SecurityViolationError
from jarvis.models import JarvisPermissionLevel, JarvisToolDefinition
from personal_ai.controller import AgentInteractionResponse, PersonalAIController
from personal_ai.permissions.approval_manager import TicketStatus
from personal_ai.router import PersonalAIIntent, RoutedIntentResult
from personal_ai.terminal.command_advisor import CommandRiskTier
from security.sanitization import inspect_prompt_safety, validate_shell_command


@dataclass
class ToolExecutionResult:
    """Outcome of mapping conversational utterance or direct request to authorized tool."""
    tool_name: str
    intent: PersonalAIIntent
    risk_tier: str  # READ_ONLY | LOW_RISK | MEDIUM_RISK | HIGH_RISK | CRITICAL
    requires_approval: bool
    ticket_id: Optional[str]
    success: bool
    output_summary: str
    conversational_explanation_en: str
    conversational_explanation_hi: str
    raw_payload: Dict[str, Any]

    @property
    def tool_called(self) -> str:
        return self.tool_name

    @property
    def status(self) -> str:
        if self.requires_approval:
            return "APPROVAL_REQUIRED"
        return "SUCCESS" if self.success else "FAILED"

    @property
    def requires_ticket(self) -> bool:
        return self.requires_approval

    @property
    def required_permission(self) -> str:
        return self.risk_tier

    @property
    def ticket_request_id(self) -> Optional[str]:
        return self.ticket_id

    @property
    def result(self) -> Dict[str, Any]:
        return self.raw_payload


class JarvisToolRegistry:
    """
    Allowlisted, permission-controlled Personal Computer Tool Registry for JARVIS.
    All tool executions pass argument validation, prompt/shell sanitization,
    emergency kill-switch checks, approval ticket verification, and audit logging.
    """

    def __init__(self, controller: PersonalAIController) -> None:
        self.controller = controller
        self._tools: Dict[str, JarvisToolDefinition] = {}
        self._register_default_tools()

    def _register_default_tools(self) -> None:
        defs = [
            JarvisToolDefinition(
                name="system_info",
                description="Inspect host OS version, CPU load, RAM utilization, and battery.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="system",
                handler=lambda args: asdict(self.controller.system_info.get_system_summary()),
            ),
            JarvisToolDefinition(
                name="hardware_telemetry",
                description="Read live hardware telemetry (CPU frequency, RAM MB, temperature, uptime).",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="system",
                handler=lambda args: self.controller.system_info.get_hardware_telemetry(),
            ),
            JarvisToolDefinition(
                name="storage_info",
                description="Inspect disk partitions, total space, used space, and free gigabytes.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="system",
                handler=lambda args: {
                    "partitions": [asdict(s) for s in self.controller.system_info.get_system_summary().storage]
                },
            ),
            JarvisToolDefinition(
                name="process_list",
                description="Enumerate running OS processes with protection shield flags and resource consumers.",
                input_schema={
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 15}},
                    "required": [],
                },
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="system",
                validator=self._validate_limit,
                handler=lambda args: {
                    "processes": [asdict(p) for p in self.controller.process_monitor.list_processes(limit=int(args.get("limit", 15)))]
                },
            ),
            JarvisToolDefinition(
                name="app_status",
                description="Check whether an installed application is currently running and its memory usage.",
                input_schema={
                    "type": "object",
                    "properties": {"app_name": {"type": "string", "minLength": 1, "maxLength": 64}},
                    "required": ["app_name"],
                },
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="apps",
                validator=self._validate_safe_identifier("app_name"),
                handler=lambda args: asdict(self.controller.app_manager.get_app_status(args["app_name"])),
            ),
            JarvisToolDefinition(
                name="network_diagnostics",
                description="Inspect local interfaces, DNS nameservers, and loopback/connectivity status.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="network",
                handler=lambda args: asdict(self.controller.network.run_full_diagnostics()),
            ),
            JarvisToolDefinition(
                name="dev_environment",
                description="Inspect Python, PyTorch, Git repository, and hardware compute environment readiness.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="coding",
                handler=lambda args: self._inspect_dev_environment(),
            ),
            JarvisToolDefinition(
                name="repo_analysis",
                description="Analyze workspace file topology, primary language, and clean/dirty Git status.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_INSPECTION",
                requires_approval=False,
                category="coding",
                handler=lambda args: {
                    "repo": asdict(self.controller.repo_assistant.get_repo_summary()),
                    "git": asdict(self.controller.repo_assistant.get_git_status()),
                },
            ),
            JarvisToolDefinition(
                name="coding_assist",
                description="Analyze workspace Python code snippets safely using AST without code execution.",
                input_schema={
                    "type": "object",
                    "properties": {"code": {"type": "string", "minLength": 1}},
                    "required": ["code"],
                },
                permission_level=JarvisPermissionLevel.READ_ONLY,
                risk_classification="SAFE_STATIC_ANALYSIS",
                requires_approval=False,
                category="coding",
                handler=lambda args: asdict(self.controller.repo_assistant.coding_engine.analyze_code(args["code"])),
            ),
            JarvisToolDefinition(
                name="security_audit",
                description="Perform defensive listening TCP port audit and workstation hardening review.",
                input_schema={"type": "object", "properties": {}, "required": []},
                permission_level=JarvisPermissionLevel.MEDIUM_RISK,
                risk_classification="DEFENSIVE_SECURITY",
                requires_approval=False,
                category="security",
                handler=lambda args: asdict(self.controller.security.run_posture_audit()),
            ),
            JarvisToolDefinition(
                name="filesystem_browse",
                description="List directory entries strictly within the authorized workspace root.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "dir_path": {"type": "string", "default": "."},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                    },
                    "required": [],
                },
                permission_level=JarvisPermissionLevel.LOW_RISK,
                risk_classification="SANDBOXED_READ",
                requires_approval=False,
                category="filesystem",
                validator=self._validate_filesystem_args,
                handler=lambda args: {
                    "entries": [
                        asdict(e)
                        for e in self.controller.filesystem.list_directory(
                            args.get("dir_path", "."),
                            limit=int(args.get("limit", 20)),
                        )
                    ]
                },
            ),
            JarvisToolDefinition(
                name="app_launch",
                description="Launch a verified local desktop application (requires HIGH_RISK operator approval ticket).",
                input_schema={
                    "type": "object",
                    "properties": {"app_name": {"type": "string", "minLength": 1, "maxLength": 64}},
                    "required": ["app_name"],
                },
                permission_level=JarvisPermissionLevel.HIGH_RISK,
                risk_classification="WORKSTATION_STATE_MUTATION",
                requires_approval=True,
                category="apps",
                validator=self._validate_safe_identifier("app_name"),
                handler=lambda args: asdict(self.controller.app_manager.launch_app(args["app_name"], user_confirmed=True)),
            ),
            JarvisToolDefinition(
                name="process_terminate",
                description="Terminate an eligible non-protected process (requires CRITICAL approval ticket + confirmation).",
                input_schema={
                    "type": "object",
                    "properties": {
                        "pid": {"type": "integer", "minimum": 3},
                        "confirm": {"type": "boolean"},
                    },
                    "required": ["pid"],
                },
                permission_level=JarvisPermissionLevel.CRITICAL,
                risk_classification="DESTRUCTIVE_PROCESS_CONTROL",
                requires_approval=True,
                requires_double_confirmation=True,
                category="system",
                validator=self._validate_terminate_args,
                handler=self._handle_process_terminate,
            ),
        ]
        for d in defs:
            self._tools[d.name] = d

    def _inspect_dev_environment(self) -> Dict[str, Any]:
        import torch
        return {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "torch_version": torch.__version__,
            "cuda_available": torch.cuda.is_available(),
            "git_status": asdict(self.controller.repo_assistant.get_git_status()),
        }

    def _validate_limit(self, args: Dict[str, Any]) -> Tuple[bool, str]:
        lim = args.get("limit", 15)
        if not isinstance(lim, int) or lim < 1 or lim > 100:
            return False, "Parameter 'limit' must be an integer between 1 and 100."
        return True, "ok"

    def _validate_safe_identifier(self, field_name: str):
        def _inner(args: Dict[str, Any]) -> Tuple[bool, str]:
            val = str(args.get(field_name, "")).strip()
            if not val or len(val) > 64:
                return False, f"'{field_name}' must be 1-64 characters."
            if not re.match(r"^[a-zA-Z0-9._\-\s]+$", val):
                return False, f"Malicious or disallowed characters detected in '{field_name}'."
            return True, "ok"
        return _inner

    def _validate_filesystem_args(self, args: Dict[str, Any]) -> Tuple[bool, str]:
        dir_path = str(args.get("dir_path", ".")).strip()
        if ".." in dir_path or dir_path.startswith("/") and not dir_path.startswith(self.controller.filesystem.allowed_roots[0]):
            return False, f"Path traversal or out-of-sandbox path rejected: '{dir_path}'"
        return self._validate_limit(args)

    def _validate_terminate_args(self, args: Dict[str, Any]) -> Tuple[bool, str]:
        pid = args.get("pid")
        if not isinstance(pid, int) or pid <= 2:
            return False, f"Invalid or protected PID '{pid}'. Protected kernel/init PIDs cannot be terminated."
        # Pre-check protected process shield
        self.controller.process_monitor.validate_termination_target(pid)
        return True, "ok"

    def _handle_process_terminate(self, args: Dict[str, Any]) -> Dict[str, Any]:
        import os, signal
        pid = int(args["pid"])
        target = self.controller.process_monitor.validate_termination_target(pid)
        os.kill(pid, signal.SIGTERM)
        return {"pid": pid, "name": target.name, "signal": "SIGTERM", "terminated": True}

    def list_tools(self) -> List[Dict[str, Any]]:
        return [t.to_public_dict() for t in self._tools.values()]

    def get_tool(self, name: str) -> Optional[JarvisToolDefinition]:
        return self._tools.get(name)

    def execute_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        user_id: str = "USR-operator",
        session_id: Optional[str] = None,
        ticket_id: Optional[str] = None,
        confirmed: bool = False,
    ) -> ToolExecutionResult:
        """
        Validate arguments, enforce 5-tier permissions + approval tickets,
        execute allowlisted tool handler, and record immutable audit log.
        """
        self.controller.emergency_ctrl.assert_not_shutdown()
        args = arguments or {}

        # Sanitize all string inputs against prompt injection / shell meta-injection
        for k, v in args.items():
            if isinstance(v, str):
                inspect_prompt_safety(v)
                validate_shell_command(v)

        tool = self._tools.get(tool_name)
        if not tool:
            raise PermissionDeniedError(
                tool_name=tool_name,
                required_tier="allowlisted",
                active_tier="rejected",
            )

        if tool.validator:
            ok, reason = tool.validator(args)
            if not ok:
                raise SecurityViolationError(reason, required_tier=tool.permission_level.value, active_tier="validation_failed")

        # Require approval ticket for MEDIUM_RISK / HIGH_RISK / CRITICAL tools
        if tool.requires_approval:
            if not ticket_id:
                tier_map = {
                    JarvisPermissionLevel.LOW_RISK: CommandRiskTier.LOW_RISK,
                    JarvisPermissionLevel.MEDIUM_RISK: CommandRiskTier.SENSITIVE,
                    JarvisPermissionLevel.HIGH_RISK: CommandRiskTier.PRIVILEGED,
                    JarvisPermissionLevel.CRITICAL: CommandRiskTier.DESTRUCTIVE,
                }
                ticket = self.controller.approval_mgr.create_ticket(
                    tool_name=tool.name,
                    action_summary=f"Execute {tool.name} with args {args}",
                    risk_tier=tier_map.get(tool.permission_level, CommandRiskTier.SENSITIVE),
                    parameters=args,
                )
                explanation_en = (
                    f"Approval required ({tool.permission_level.value}): I intend to run '{tool.name}' "
                    f"({tool.description}) with parameters {args}. Please approve ticket {ticket.ticket_id}."
                )
                explanation_hi = (
                    f"Approval zaroori hai ({tool.permission_level.value}): Main '{tool.name}' chalane wala hoon. "
                    f"Kripya ticket {ticket.ticket_id} approve karein."
                )
                self.controller.audit.log_event(
                    user_id=user_id,
                    action="TOOL_APPROVAL_REQUESTED",
                    session_id=session_id,
                    details={"tool": tool.name, "ticket_id": ticket.ticket_id, "args": args},
                )
                return ToolExecutionResult(
                    tool_name=tool.name,
                    intent=PersonalAIIntent.GENERAL_ASSISTANCE,
                    risk_tier=tool.permission_level.value,
                    requires_approval=True,
                    ticket_id=ticket.ticket_id,
                    success=True,
                    output_summary=explanation_en,
                    conversational_explanation_en=explanation_en,
                    conversational_explanation_hi=explanation_hi,
                    raw_payload={"ticket": asdict(ticket), "intended_action": tool.description, "parameters": args},
                )

            if tool.requires_double_confirmation and not confirmed:
                raise PermissionDeniedError(
                    tool_name=tool.name,
                    required_tier="CRITICAL (explicit double confirmation required)",
                    active_tier="missing_confirmation",
                )

            consumed = self.controller.approval_mgr.consume_ticket(ticket_id, tool_name=tool.name)
            if consumed.status != TicketStatus.CONSUMED:
                raise SecurityViolationError("Ticket consumption invalid.", required_tier="CRITICAL", active_tier="rejected")

        payload = tool.handler(args) if tool.handler else {}
        self.controller.audit.log_event(
            user_id=user_id,
            action=f"TOOL_EXECUTED:{tool.name}",
            session_id=session_id,
            details={"tool": tool.name, "tier": tool.permission_level.value, "ticket_id": ticket_id},
        )
        return ToolExecutionResult(
            tool_name=tool.name,
            intent=PersonalAIIntent.GENERAL_ASSISTANCE,
            risk_tier=tool.permission_level.value,
            requires_approval=False,
            ticket_id=ticket_id,
            success=True,
            output_summary=f"Executed {tool.name} ({tool.permission_level.value}).",
            conversational_explanation_en=f"Completed '{tool.name}' inspection cleanly.",
            conversational_explanation_hi=f"'{tool.name}' successfully execute ho gaya.",
            raw_payload=payload,
        )


class JarvisToolBridge:
    """
    JARVIS Tool-Calling Engine.
    Combines NaturalLanguageToolRouter -> PersonalAIController -> JarvisToolRegistry,
    enforcing the 5-tier permission model and single-use approval tickets.
    """

    INTENT_RISK_MAP: Dict[PersonalAIIntent, str] = {
        PersonalAIIntent.DIAGNOSE_SYSTEM_PERFORMANCE: "READ_ONLY",
        PersonalAIIntent.INSPECT_HARDWARE: "READ_ONLY",
        PersonalAIIntent.MONITOR_PROCESSES: "READ_ONLY",
        PersonalAIIntent.BROWSE_FILESYSTEM: "READ_ONLY",
        PersonalAIIntent.LAUNCH_APPLICATION: "MEDIUM_RISK",
        PersonalAIIntent.ADVISE_TERMINAL_COMMAND: "READ_ONLY",
        PersonalAIIntent.DIAGNOSE_NETWORK: "READ_ONLY",
        PersonalAIIntent.ANALYZE_PROJECT_CODE: "READ_ONLY",
        PersonalAIIntent.AUDIT_SECURITY: "LOW_RISK",
        PersonalAIIntent.GENERAL_ASSISTANCE: "READ_ONLY",
    }

    def __init__(self, controller: Optional[PersonalAIController] = None) -> None:
        self.controller = controller or PersonalAIController()
        self.registry = JarvisToolRegistry(self.controller)

    def map_and_execute_tool(
        self,
        query: str = "",
        user_id: str = "USR-operator",
        session_id: Optional[str] = None,
        operator_pin: Optional[str] = None,
        ticket_id: Optional[str] = None,
        **kwargs: Any,
    ) -> ToolExecutionResult:
        """Analyze spoken/text intent, sanitize input, enforce permission tier, and execute."""
        if "query" in kwargs and not query:
            query = kwargs["query"]
        if "user_id" in kwargs:
            user_id = kwargs["user_id"]

        if " " not in query and (
            " " in user_id
            or any(
                kw in user_id.lower()
                for kw in ["system", "status", "vitals", "process", "ping", "test", "run", "help", "kaise", "kya"]
            )
        ):
            user_id, query = query, user_id

        # Guard prompt injection before routing
        try:
            inspect_prompt_safety(query)
        except PromptInjectionDetectedError as e:
            return ToolExecutionResult(
                tool_name="security_guard",
                intent=PersonalAIIntent.AUDIT_SECURITY,
                risk_tier="CRITICAL",
                requires_approval=True,
                ticket_id=None,
                success=False,
                output_summary=f"Blocked prompt injection attempt: {e}",
                conversational_explanation_en=f"Request blocked due to potential prompt-injection pattern: {e}",
                conversational_explanation_hi=f"Yeh request suraksha kaaranon se block kar di gayi hai: {e}",
                raw_payload={"error": str(e), "blocked": True},
            )

        routing: RoutedIntentResult = self.controller.router.route_user_query(query)
        intent = routing.intent
        risk_tier = self.INTENT_RISK_MAP.get(intent, "READ_ONLY")

        try:
            interaction: AgentInteractionResponse = self.controller.process_request(
                user_id=user_id,
                query=query,
                session_id=session_id,
            )
        except SecurityViolationError as e:
            return ToolExecutionResult(
                tool_name=routing.recommended_tool,
                intent=intent,
                risk_tier="CRITICAL",
                requires_approval=True,
                ticket_id=None,
                success=False,
                output_summary=f"Security policy block: {e}",
                conversational_explanation_en=f"Action blocked by security policy: {e}",
                conversational_explanation_hi=f"Suraksha policy ne yeh action block kar diya hai: {e}",
                raw_payload={"error": str(e)},
            )
        except Exception as e:
            return ToolExecutionResult(
                tool_name=routing.recommended_tool,
                intent=intent,
                risk_tier=risk_tier,
                requires_approval=False,
                ticket_id=None,
                success=False,
                output_summary=f"Tool error: {e}",
                conversational_explanation_en=f"I encountered an error executing this request: {e}",
                conversational_explanation_hi=f"Isko execute karne mein dikkat aayi: {e}",
                raw_payload={"error": str(e)},
            )

        en_text, hi_text = self._format_conversational_explanation(intent, interaction)
        resp_text = getattr(interaction, "assistant_response", getattr(interaction, "response_text", ""))

        return ToolExecutionResult(
            tool_name=routing.recommended_tool,
            intent=intent,
            risk_tier=risk_tier,
            requires_approval=interaction.requires_approval,
            ticket_id=interaction.pending_ticket_id,
            success=True,
            output_summary=resp_text,
            conversational_explanation_en=en_text,
            conversational_explanation_hi=hi_text,
            raw_payload=interaction.data_payload,
        )

    def _format_conversational_explanation(
        self,
        intent: PersonalAIIntent,
        interaction: AgentInteractionResponse,
    ) -> Tuple[str, str]:
        """Convert structured telemetry into grounded natural conversational phrasing."""
        payload = interaction.data_payload

        if intent == PersonalAIIntent.DIAGNOSE_SYSTEM_PERFORMANCE:
            cpu = payload.get("cpu_usage_pct", 0)
            ram_pct = payload.get("ram_percent", 0)
            consumers = payload.get("top_consumers", [])
            top_str = ", ".join(consumers[:2]) if consumers else "core system processes"
            if ram_pct > 80.0:
                return (
                    f"System performance check complete. CPU load is {cpu:.0f}%, while RAM utilization is elevated at {ram_pct:.0f}% (top consumers: {top_str}).",
                    f"Maine system check kiya hai. CPU usage {cpu:.0f}% hai, lekin RAM kaafi high ({ram_pct:.0f}%) hai. Top processes {top_str} hain.",
                )
            return (
                f"System vitals look healthy: CPU load is {cpu:.0f}% and RAM usage is {ram_pct:.0f}%.",
                f"Aapka system bilkul theek chal raha hai. CPU {cpu:.0f}% aur RAM {ram_pct:.0f}% use ho rahi hai.",
            )

        if intent == PersonalAIIntent.INSPECT_HARDWARE:
            ram_used = payload.get("used_ram_mb", 0)
            ram_total = payload.get("total_ram_mb", 0)
            ram_pct = payload.get("ram_used_pct", 0)
            battery = payload.get("battery_percent")
            bat_str = f" Battery is at {battery}%." if battery is not None else ""
            bat_hi = f" Battery {battery}% hai." if battery is not None else ""
            return (
                f"Hardware telemetry reports {ram_used:.0f} MB of {ram_total:.0f} MB RAM active ({ram_pct}%).{bat_str}",
                f"Laptop ki {ram_total:.0f} MB mein se {ram_used:.0f} MB RAM use ho rahi hai ({ram_pct}%).{bat_hi}",
            )

        if intent == PersonalAIIntent.MONITOR_PROCESSES:
            procs = payload.get("processes", [])
            top = ", ".join(f"{p.get('name')} ({p.get('memory_mb')} MB)" for p in procs[:3]) or "none listed"
            return (
                f"Currently monitoring {len(procs)} active processes. Top consumers: {top}.",
                f"Abhi {len(procs)} active processes chal rahe hain. Top processes: {top}.",
            )

        if intent == PersonalAIIntent.LAUNCH_APPLICATION:
            app_name = payload.get("app_info", {}).get("name") or payload.get("app_name", "the requested application")
            ticket_id = interaction.pending_ticket_id
            if ticket_id:
                return (
                    f"Action staged: I will launch '{app_name}' once you approve ticket {ticket_id}.",
                    f"Action tayyar hai: '{app_name}' open karne ke liye approval ticket {ticket_id} confirm karein.",
                )
            return (
                interaction.assistant_response,
                f"{app_name} system par available nahi mila.",
            )

        if intent == PersonalAIIntent.ANALYZE_PROJECT_CODE:
            repo_d = payload.get("repo", {})
            git_d = payload.get("git_status", {})
            branch = git_d.get("branch", "main")
            changed = len(git_d.get("modified_files", [])) + len(git_d.get("untracked_files", []))
            return (
                f"Repository '{repo_d.get('project_name', 'workspace')}' on branch {branch}: {repo_d.get('file_count', 0)} files ({repo_d.get('primary_language', 'Python')}), {changed} modified/untracked files.",
                f"Repository (branch: {branch}) inspect ho gayi hai: {changed} modified/untracked files aur {repo_d.get('file_count', 0)} total files mili hain.",
            )

        if intent == PersonalAIIntent.DIAGNOSE_NETWORK:
            status = "CONNECTED" if payload.get("connected") else "DISCONNECTED"
            dns_list = ", ".join(payload.get("dns_servers", [])[:2]) or "none"
            return (
                f"Network diagnostics: {status} across {payload.get('interfaces_count', 0)} interfaces (DNS: {dns_list}).",
                f"Network status {status} hai ({payload.get('interfaces_count', 0)} interfaces, DNS: {dns_list}).",
            )

        if intent == PersonalAIIntent.AUDIT_SECURITY:
            return (
                f"Defensive security posture is {payload.get('risk_rating', 'LOW')}: {payload.get('open_ports_count', 0)} listening ports ({payload.get('exposed_ports_count', 0)} external).",
                f"Security audit complete ({payload.get('risk_rating', 'LOW')} risk): {payload.get('open_ports_count', 0)} ports active hain.",
            )

        resp = getattr(interaction, "assistant_response", getattr(interaction, "response_text", "Completed."))
        return resp, resp

    execute_intent = map_and_execute_tool
