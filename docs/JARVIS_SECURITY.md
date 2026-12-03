# JARVIS Security Model & Permission Boundaries (`docs/JARVIS_SECURITY.md`)

**System:** 404 FOUNDERS Phase 13  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Core Security Principles

1. **Zero Unauthorized External Calls:** Voice recognition, biometrics, intent parsing, and tool dispatch never transmit user audio, credentials, or files to third-party cloud APIs.
2. **No Unrestricted Shell Execution:** `JarvisToolBridge` strictly maps intents onto 13 allowlisted tools in `JarvisToolRegistry` (`jarvis/tool_bridge.py`). Every string parameter undergoes `inspect_prompt_safety()` and `validate_shell_command()` inspection before reaching any handler.
3. **Voice Is Convenience Identity — Never Standalone Root Authority:**
   - Wake-word detection only wakes the UI/listener state and grants **zero** execution privilege.
   - Speaker verification gating uses experimental 32-dim spectral vectors (`is_production_grade=False`).
   - Mutating / destructive tools (`HIGH_RISK`, `CRITICAL`) **always** require a cryptographic single-use `ApprovalManager` ticket (`TICK-...`) approved via operator decision — never auto-approved by voice alone.

---

## 2. 5-Tier Permission Matrix (`JarvisPermissionLevel`)

| Tier | Approval Required | Double Confirmation | Assigned Tools |
|---|---|---|---|
| `READ_ONLY` | No | No | `system_info`, `hardware_telemetry`, `storage_info`, `process_list`, `app_status`, `network_diagnostics`, `dev_environment`, `repo_analysis`, `coding_assist` |
| `LOW_RISK` | No | No | `filesystem_browse` (sandboxed strictly to authorized workspace root) |
| `MEDIUM_RISK` | No | No | `security_audit` (read-only defensive port & posture inspection) |
| `HIGH_RISK` | Yes (`TICK-...`) | Optional | `app_launch` (verified local desktop apps/executables only) |
| `CRITICAL` | Yes (`TICK-...`) | Yes (`confirmed=True`) | `process_terminate` (enforces protected OS/init/self PID shield + `os.kill`) |

Before requesting approval on `HIGH_RISK` / `CRITICAL` actions, JARVIS returns a bilingual **explain-before-execution** summary stating the tool name, intended action, parameters, and ticket ID.

---

## 3. Authentication & WebSocket Protections

- **Strict Invalid Token Rejection:** `_get_current_user` in [`api/rest/routes.py`](file:///home/priyanshu_0146/404%20Founders%20AI/api/rest/routes.py) immediately returns `401 Unauthorized` whenever an invalid, expired, or forged `Authorization: Bearer <token>` header or `founders_session` cookie is supplied — it never silently falls back to `ADMIN`.
- **Production Mandatory Auth:** Setting `FOUNDERS_REQUIRE_AUTH=true` (enabled by default in `docker-compose.prod.yml`) blocks all unauthenticated REST calls.
- **WebSocket Token Validation:** `/ws/v1/jarvis` closes with WebSocket code `1008` when an invalid/expired token is supplied in `?token=` or `Authorization`.
- **Biometric Vault:** AES-256-GCM authenticated encryption backed by `FOUNDERS_BIOMETRIC_KEY` or `0600` `data/.jarvis_biometric.key` plus single-frequency flat-sine spoof rejection (`SPOOF_SUSPECTED`).
- **Emergency Kill Switch:** `POST /api/v1/jarvis/emergency-stop` (or HUD `EMERGENCY STOP` button / WS `emergency_stop`) halts audio playback, disables wake-word listening, revokes pending tickets, transitions sessions to `SHUTDOWN`, and blocks tool execution until reset.
