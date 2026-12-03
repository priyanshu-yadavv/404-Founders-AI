# JARVIS Assistant Architecture (`docs/JARVIS_ARCHITECTURE.md`)

**System:** 404 FOUNDERS Phase 13  
**Tagline:** Intelligence Without Boundaries.

---

## 1. End-to-End Pipeline

```mermaid
flowchart LR
    UI["#view-jarvis HUD\n(WebAudio 16kHz + Web Speech)"] -->|REST / WS /ws/v1/jarvis| API["FastAPI Routes & WS Handler"]
    API --> SVC["JarvisService (Singleton Orchestrator)"]
    SVC --> WW["WakeWordDetector\n(RMS + Phrase + ALSA Probe)"]
    SVC --> BIO["VoiceBiometricsEngine\n(32-dim Formant + AES-256-GCM Vault)"]
    SVC --> STT["JarvisSTTEngine\n(VAD + en/hi/hinglish)"]
    SVC --> ENG["JarvisConversationEngine\n(State Machine + Context)"]
    ENG --> MEM["ShortTermMemory + SQLite"]
    ENG -->|System / OS Intent| TB["JarvisToolBridge + JarvisToolRegistry\n(13 Allowlisted Tools, 5-Tier RBAC)"]
    ENG -->|Cognitive / Math / Code| CIR["CentralIntelligenceRouter\n(12 Modular Engines)"]
    TB --> PAI["PersonalAIController\n(ApprovalManager + EmergencyController + Audit)"]
    ENG --> TTS["JarvisTTSEngine\n(Formant WAV + Queue + Barge-In)"]
    SVC --> PRO["ProactiveAssistanceEngine\n(Vitals / Dev / Approvals + Quiet Hours)"]
```

---

## 2. State Machine & Valid Transitions

Defined in [`jarvis/models.py`](file:///home/priyanshu_0146/404%20Founders%20AI/jarvis/models.py):

- **States:** `STANDBY`, `IDLE`, `LISTENING`, `WAKE_WORD_DETECTED`, `WAKE_DETECTED`, `VERIFYING_VOICE`, `VERIFYING`, `ACTIVE`, `PROCESSING`, `SPEAKING`, `INTERRUPTED`, `ACCESS_DENIED`, `ERROR`, `SHUTDOWN`.
- **Emergency Lock:** Transitioning to `SHUTDOWN` via `trigger_emergency_stop()` freezes active sessions, clears TTS queues, revokes pending tickets, disables the wake-word listener, and blocks tool execution (`SecurityViolationError`) until an operator calls `reset_emergency_stop()`.
- **Validation:** `is_valid_state_transition(current, target)` prevents illegal direct jumps such as `SHUTDOWN -> SPEAKING`.

---

## 3. Data Persistence Schema (`database/schema.py`)

- `voice_profiles`: Encrypted 32-dim embedding blobs, GCM nonces, `verification_threshold`, `anti_spoofing_enabled`, `sample_count`, `is_active`.
- `voice_sessions`: Active JARVIS session state tracking (`STANDBY`, `LISTENING`, `SHUTDOWN`, etc.) and timestamps.
- `voice_audit_log`: Immutable audit ledger for enrollment, verification outcomes, tool execution, ticket decisions, barge-in interrupts, and emergency stops.
- `proactive_settings`: Persisted monitoring enablement, quiet hours (`22:00`–`08:00`), CPU/RAM/disk/battery thresholds, cooldown interval, and enabled categories.

---

## 4. Scoped Frontend Dual-Theme Architecture

- **Global Application Views:** Maintain the **Warm Neutral** aesthetic (`#F4F0E8` / `#FFFFFF` / `#343D35` defined under `:root` and `[data-theme]` in `frontend/public/style.css`).
- **JARVIS Command Center (`#view-jarvis`, `#modalVoiceEnrollment`, `#modalJarvisPermissions`):** Scoped exclusively under `.jarvis-command-center`, `.jcc-*`, and `.jcc-modal-theme`:
  - Deep Charcoal / Obsidian Canvas: `#080B0A`
  - Terminal Slate Surfaces: `#0D1412`, `#111B17`
  - Matrix Neon Green Accents: `#39FF88`
  - Cyber Teal Highlights: `#00D9FF`
  - High-Contrast Ledger Text: `#E8F5ED` & `#82958A`
  - Borders & Gridlines: `#20382C`
