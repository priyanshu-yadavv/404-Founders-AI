# Autonomous Agent Security & Permission Control (`docs/AGENT_SECURITY.md`)

**System:** 404 FOUNDERS Phase 14  
**Tagline:** Intelligence Without Boundaries.

---

## 1. 5-Tier Autonomy Control Hierarchy

| Level | Name | Allowed Behavior |
|---|---|---|
| `LEVEL 0` | Observation Only | Only inspect agent status & generate `PROPOSED_PLAN`; execution blocked with `403` / `PermissionDeniedError`. |
| `LEVEL 1` | Analysis & Recommendations | Safe cognitive intake & verification only (`PlanningAgent`, `ReviewAgent`). |
| `LEVEL 2` | Approved Read-Only Tools *(Default)* | Read-only repo, security posture, dataset, research, and system inspection tools. |
| `LEVEL 3` | Approved Reversible Operations | Scoped test execution or reversible workstation ops **strictly requiring action-bound approval checkpoint**. |
| `LEVEL 4` | Multi-Step Checkpoints | Complex multi-step workflows pausing at operator checkpoints before every privileged step. |

Effective autonomy ceiling for any subtask is `min(global_active_level, task_autonomy_level, agent_spec.max_autonomy_level)`.

---

## 2. Threat Protections Verified

1. **Action-Bound Approval Replay & Tampering Prevention:** Each approval computes `SHA-256(task_id | subtask_id | agent_id | action_name | canonical_params_json)`. Modifying parameters after approval raises `SecurityViolationError("hash mismatch")`, and re-deciding a non-`PENDING` approval is rejected.
2. **Untrusted Agent Output Isolation:** All `AgentMessage` envelopes carry `is_untrusted_content: bool`, scrub secrets (`sk-...`, `password=...`, private keys) via `MemorySecurityManager.scrub_secrets()`, and NEVER confer permissions or modify trust state.
3. **Prompt & Shell Injection Guard:** `AutonomousPermissionManager.assert_safe_execution()` runs `inspect_prompt_safety()` and `validate_shell_command()` on subtask parameters prior to dispatch.
4. **Anti-Loop & Unbounded Retry Defense:** Subtask count capped at `MAX_SUBTASKS = 12`; DAG checked for cycles; retries bounded per subtask; disabled agents fail immediately (`AGENT_DISABLED`).
5. **Global Emergency Kill Switch:** `POST /api/v1/agents/emergency-stop` (or HUD / WebSocket `emergency_stop`) sets all cancellation events, activates `EmergencyShutdownController`, revokes pending tickets, transitions running tasks to `BLOCKED`, and blocks new execution until reset.
6. **Authentication:** All Phase 14 REST routes enforce `_get_current_user` (`401` on invalid Bearer token); `/ws/v1/agents` closes with code `1008` on invalid tokens.
