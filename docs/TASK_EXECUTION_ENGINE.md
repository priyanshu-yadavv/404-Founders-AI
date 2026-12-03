# Task Execution Engine (`docs/TASK_EXECUTION_ENGINE.md`)

**System:** 404 FOUNDERS Phase 14  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Task & Subtask Lifecycle States

Defined in [`agent/execution/models.py`](file:///home/priyanshu_0146/404%20Founders%20AI/agent/execution/models.py):

`CREATED` -> `PLANNING` -> `READY` -> `RUNNING` -> `VERIFYING` -> `COMPLETED`

Additional safety states:
- `WAITING_FOR_APPROVAL`: Pauses execution when a subtask requires `LEVEL 3+` or operator approval checkpoint.
- `BLOCKED`: Dependency incomplete, approval rejected, emergency stop triggered, or server restarted mid-flight.
- `CANCELLED`: Halted cooperatively via cancellation `threading.Event`.
- `FAILED`: Agent disabled, permission guard blocked input, timeout expired, or subtasks failed after bounded retries.

---

## 2. Wave Scheduling, Retries & Cancellation

1. **Topological Wave Decomposition:** `AutonomousTaskPlanner._compute_waves()` assigns each subtask to depth wave `k = 1 + max(depth(dep))` (wave `0` has zero dependencies).
2. **Parallel Wave Execution:** Within each wave, independent subtasks execute concurrently up to `MAX_CONCURRENT_AGENTS = 2` with per-subtask timeouts (`timeout_seconds`).
3. **Bounded Retries:** Transient execution failures retry up to `max_retries` (`<= 2`); security blocks, disabled agents, and cancellations abort immediately without spinning retry loops.
4. **SQLite Persistence & Restart Recovery:**
   - Tables (`autonomous_agents`, `autonomous_tasks`, `autonomous_subtasks`, `autonomous_messages`, `autonomous_approvals`) created via Migration 4 (`database/schema.py`).
   - Uses SQLite `ON CONFLICT(...) DO UPDATE SET ...` rather than `INSERT OR REPLACE` so foreign-key `ON DELETE CASCADE` children (`autonomous_approvals`, `autonomous_messages`) are never dropped across status updates.
   - On reboot, `_load_persisted_tasks()` recovers all records and marks interrupted `RUNNING`/`PLANNING`/`VERIFYING` jobs cleanly as `BLOCKED`.
