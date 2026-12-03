# Multi-Agent Architecture (`docs/MULTI_AGENT_ARCHITECTURE.md`)

**System:** 404 FOUNDERS Phase 14  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Orchestration Topology

```mermaid
flowchart TD
    User["User Objective (JARVIS / UI / REST)"] --> Planner["AutonomousTaskPlanner\n(DAG Waves + Resource Estimate)"]
    Planner -->|PROPOSED_PLAN / Task Created| Orch["AutonomousOrchestrator\n(Max 2 CPU Workers)"]
    Orch --> Perm{"AutonomousPermissionManager\nLevel 0..4 + Action Hash"}
    Perm -->|LEVEL 0 or Pending Approval| Wait["WAITING_FOR_APPROVAL / Block"]
    Perm -->|Authorized| Wave["Parallel & Sequential Wave Scheduler"]
    Wave --> P["PlanningAgent\n(Scope & Memory Context)"]
    Wave --> R["ResearchAgent\n(Docs + Hybrid Memory + Contradictions)"]
    Wave --> C["CodingAgent\n(Repo Topology + Git + AST + Scoped Tests)"]
    Wave --> S["CybersecurityAgent\n(Ports + Secret Scan + CVSS)"]
    Wave --> D["DataAnalysisAgent\n(Benchmarks + SQLite Stats + Math)"]
    Wave --> Sys["SystemAgent\n(CPU/RAM/Disk/Procs/Net Telemetry)"]
    P & R & C & S & D & Sys --> Rev["ReviewAgent\n(SelfEvaluationEngine + Evidence & Secret Audit)"]
    Rev -->|Verified| Done["COMPLETED + Final Report + Memory Log"]
    Orch <-->|Events| WS["/ws/v1/agents & #view-agents HUD"]
```

---

## 2. Specialized Agent Contracts

| Agent ID | Role | Max Autonomy | Core Backends Used |
|---|---|---|---|
| `planning_agent` | Scope & Dependency Coordinator | `LEVEL 1` | `AutonomousTaskPlanner`, `HybridMemoryRetrievalEngine` |
| `research_agent` | Knowledge & Doc Synthesis | `LEVEL 2` | `FileSystemAssistant`, `ResearchAnalysisEngine`, `MemorySecurityManager` |
| `coding_agent` | Repo, Git, AST & Scoped Tests | `LEVEL 3` | `RepositoryAssistant`, `CodingIntelligenceEngine`, `run_tests_safe()` |
| `cybersecurity_agent` | Defensive Security & Audit | `LEVEL 2` | `DefensiveSecurityAssistant`, `CybersecurityIntelligenceEngine` |
| `data_analysis_agent` | Quantitative Benchmark & DB Stats | `LEVEL 2` | `FileSystemAssistant`, `DatabaseManager`, Python `statistics` |
| `system_agent` | Host Telemetry & Controlled Ops | `LEVEL 4` | `SystemInfoProvider`, `ProcessMonitor`, `NetworkDiagnosticsModule` |
| `review_agent` | Independent Verification Gate | `LEVEL 1` | `SelfEvaluationEngine`, `MemorySecurityManager.scrub_secrets()` |

---

## 3. CPU Hardware Optimization (Dell Latitude 5400 / i5-8365U / CPU-Only)

- **Shared Intelligence Backend:** Agents share the single loaded `CentralIntelligenceRouter` and `PersonalAIController` instance cleanly (no duplicate model weights loaded into RAM).
- **Bounded Thread Pool:** `MAX_CONCURRENT_AGENTS = 2` prevents CPU oversubscription during parallel inspection waves.
- **No Background Poll Daemon Loops:** Orchestrator runs tasks on demand via bounded futures and persists state synchronously cleanly to SQLite.
