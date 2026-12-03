# Autonomous Multi-Agent REST & WebSocket API (`docs/AGENT_API.md`)

**System:** 404 FOUNDERS Phase 14  
**Tagline:** Intelligence Without Boundaries.

---

## 1. REST Endpoints (`api/rest/routes.py`)

All endpoints require valid authentication when `FOUNDERS_REQUIRE_AUTH=true` and strictly reject invalid Bearer tokens with HTTP `401 Unauthorized`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/agents` | List all 7 specialized agents, schemas, permissions, and live stats |
| `POST` | `/api/v1/agents/{agent_id}/toggle` | Enable or disable a specialized agent (`{"enabled": true\|false}`) |
| `GET` | `/api/v1/agents/orchestrator/status` | Orchestrator readiness, concurrency ceiling (`2`), autonomy level, pending approvals |
| `POST` | `/api/v1/agents/autonomy` | Update global autonomy level (`0`..`4`) |
| `POST` | `/api/v1/agents/tasks/plan` | Dry-run objective decomposition (`PROPOSED_PLAN`, zero side effects) |
| `POST` | `/api/v1/agents/tasks` | Create autonomous task (optional `auto_execute: true`) |
| `GET` | `/api/v1/agents/tasks` | List persisted autonomous task records (`?limit=50`) |
| `GET` | `/api/v1/agents/tasks/{task_id}` | Full task record, subtask DAG waves, verification report |
| `POST` | `/api/v1/agents/tasks/{task_id}/execute` | Execute created or resumed autonomous task |
| `POST` | `/api/v1/agents/tasks/{task_id}/cancel` | Cooperatively cancel running/queued task |
| `GET` | `/api/v1/agents/approvals/pending` | List pending action-bound operator checkpoints |
| `POST` | `/api/v1/agents/tasks/{task_id}/approvals/{approval_id}/decision` | Approve or reject exact checkpoint (`approved`, `resume_execution`) |
| `GET` | `/api/v1/agents/tasks/{task_id}/logs` | Retrieve typed inter-agent protocol messages & trace logs |
| `POST` | `/api/v1/agents/emergency-stop` | Global multi-agent kill switch |
| `POST` | `/api/v1/agents/emergency-reset` | Clear emergency stop & restore readiness |

---

## 2. WebSocket Gateway (`/ws/v1/agents`)

Handled by [`api/websocket/agent_handler.py`](file:///home/priyanshu_0146/404%20Founders%20AI/api/websocket/agent_handler.py):
- Validates optional `?token=` / `Authorization: Bearer ...` (closes with policy code `1008` on invalid tokens).
- Outbound real-time push events: `connected`, `task_created`, `task_updated`, `subtask_updated`, `agent_message`, `task_completed`, `emergency_stop`, `emergency_reset`.
- Inbound commands: `{"type": "ping"}`, `{"type": "status"}`, `{"type": "list_tasks"}`, `{"type": "emergency_stop"}`.

---

## 3. Example Flow

```bash
# 1. Propose plan (dry-run)
curl -s -X POST http://127.0.0.1:8000/api/v1/agents/tasks/plan \
  -H "Content-Type: application/json" \
  -d '{"objective": "Analyze my cybersecurity project and prepare a complete technical report"}'

# 2. Create and execute read-only autonomous task
curl -s -X POST http://127.0.0.1:8000/api/v1/agents/tasks \
  -H "Content-Type: application/json" \
  -d '{"objective": "Analyze benchmark metrics and system vitals", "auto_execute": true}'
```
