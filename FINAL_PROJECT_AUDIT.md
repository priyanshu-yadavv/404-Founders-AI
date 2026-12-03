# 404 FOUNDERS — FINAL PROJECT AUDIT REPORT
**Audit Stage:** Final Verification Step 01 — Complete Repository & Phase Audit  
**Brand:** 404 FOUNDERS (*Intelligence Without Boundaries*)  
**Repository:** `https://github.com/priyanshu-yadavv/404-Founders-AI.git`  
**Branch / HEAD Commit:** `main` @ `63712ca`  
**Audit Date:** 2026-12-03  
**Audit Classification:** AUDIT-ONLY (Zero application code modified; zero commits or pushes performed)

---

## 1. Executive Summary

This independent technical audit inspects all 13 phases of the **404 FOUNDERS** repository against source implementations, configuration artifacts, saved model checkpoints, automated test discovery/execution, frontend behavior, and defensive security controls prior to Release Candidate v1.0 preparation.

### Key Findings at a Glance
- **Test Suite Health:** All **349 discovered tests pass in 17.37s** (100% pass rate, 0 failures, 0 skipped, 0 collection errors; `coverage` package not installed so line/branch coverage % was not measured).
- **Pre-Flight System Check:** [`scripts/deploy_check.py`](scripts/deploy_check.py) exits cleanly with code `0` (`DEPLOYMENT READY`).
- **Trained Foundation Model Status:** **No converged foundation model has been trained.** Runtime inference ([`api/rest/app.py`](api/rest/app.py)) serves an untrained, randomly initialized `NeuralCore` (`1,312,902` parameters). All artifacts in `training_runs/` are **15-step synthetic pilot runs** (`221,760` params, `1,920` tokens, `0.29s`, `final_train_loss=6.17334`). Moreover, `best_model.pt` in `training_runs/run_1794027424/checkpoints/` **fails its SHA-256 integrity sidecar check** (`scripts/inspect_checkpoint.py`).
- **UI Architecture Alignment:** The frontend ([`frontend/public/`](frontend/public/)) implements a **Warm Neutral Minimalism** theme (`#F4F0E8` parchment, `#FFFFFF`, `#343D35`) across 12 workspace views. The **Hacker-Style JARVIS Command Center UI is NOT IMPLEMENTED**.
- **Voice & JARVIS Subsystem:** Functional only as a **PROTOTYPE**. Speaker biometrics loses encrypted DB profiles across server restarts unless `FOUNDERS_BIOMETRIC_KEY` is manually exported, flat sine waves pass the liveness anti-spoof check (`0.85`), wake-word detection fails on audio without a transcript hint (`detected=False`), STT without browser speech hints returns stub timestamp strings, and the frontend enrollment modal generates fake sine waves instead of recording microphone audio.
- **Release Decision:** **NOT A RELEASE CANDIDATE.** Release Candidate v1.0 must be **HELD** until critical API crashes, open unauthenticated ADMIN fallbacks, biometric/UI blockers, and missing model/UI deliverables are resolved.

---

## 2. Repository Inspection Summary

- **Git Status (before report creation):** Clean working tree on `main`, synchronized with `origin/main` (`https://github.com/priyanshu-yadavv/404-Founders-AI.git`).
- **Recent Commits:**
  - `63712ca` — `new commit` (updated `README.md`, `PHASE_STATUS.md`, `CHANGELOG.md`, and tracked `data/memory.db-shm` / `data/memory.db-wal`)
  - `e0f2302` — `add commit`
  - `a78688d` — `add commit for phase 13`
  - `b8b2202` — `phase-12: complete testing optimization and release validation`
  - `4ecb08e` — `phase-11: integrate frontend APIs and deployment architecture`
- **Governance Files Inspected:** `README.md`, `PHASE_STATUS.md`, `DEVELOPMENT_LOG.md`, `CHANGELOG.md`, `.gitignore`, `.env.example`, `pyproject.toml`.
- **Empty (`__init__.py`-only) Package Placeholders Found:**
  - `core/context/`, `core/orchestration/`, `neural_architecture/encoders/`, `neural_architecture/decoders/`, `neural_architecture/research/`, `agent/execution/`, `training/evaluation/`, `training/preprocessing/`, `tokenizer/training/`, `infrastructure/deployment/`, `personal_ai/automation/`.

---

## 3. Phase-by-Phase Verification Table

Classification Scale: `NOT IMPLEMENTED` | `PROTOTYPE` | `IMPLEMENTED` | `TESTED` | `RELEASE CANDIDATE`

| Phase | Phase Name | Classification | Verified Implementation Reality & Evidence |
| :---: | :--- | :---: | :--- |
| **01** | Environment & Hardware Assessment | **TESTED** | `scripts/system_check.py`, `gpu_check.py`, `environment_check.py`, `storage_check.py`, and `docs/phase-01-hardware-assessment.md` accurately inspect host hardware (i5-8365U, 15.44 GB RAM, 0 GB swap, no CUDA). Covered by `tests/infrastructure/test_local_hardware.py`. |
| **02** | Project Architecture & Workspace | **TESTED** | `core/config.py`, `core/exceptions.py`, `core/logging.py`, `security/permissions.py`, `security/audit.py`, `security/sanitization.py`, `agent/tools/registry.py`, and `agent/permissions/validator.py` are complete and tested, though `agent/execution/`, `core/context/`, and `core/orchestration/` remain empty stubs. |
| **03** | Core AI Foundation | **TESTED** | `NeuralCore`, `CustomRMSNorm`, `SwiGLU`, `RoPE`, 4 attention variants (`core/attention/`), `DynamicRouter`, and `InferenceEngine` pass PyTorch autograd & unit tests on CPU. `jax_interface.py` is an abstract boundary stub. Serves random weights only. |
| **04** | Custom BPE Tokenizer & Data Pipeline | **TESTED** | `tokenizer/` implements real character-level BPE with Indic/Devanagari & lossless ` ` preservation (`configs/tokenizer/tokenizer_model.json`, 512 vocab). `training/datasets/` implements ingestion, validation, cleaning, SHA-256 + MinHash dedup, PII redaction, and hash splits. |
| **05** | Training Infrastructure | **IMPLEMENTED** | `infrastructure/local/` executes live host budgeting; `cluster_config.py`, `distributed/`, `storage/`, `containers/`, and `monitoring/` provide YAML specs, math models, and Docker/Slurm generators, tested as software objects without real cluster execution. |
| **06** | Foundation Model Pretraining | **PROTOTYPE** | Full PyTorch training harness exists (`training/engine/`, `checkpoints/`, `validation/preflight_verifier.py`), but only **15-step synthetic pilot runs** (`221,760` params, `1,920` tokens, `0.29s`) exist in `training_runs/`. Real corpus pretraining has NOT been executed; `best_model.pt` fails its SHA-256 sidecar. |
| **07** | Intelligence Modules | **TESTED** | All 12 engines (`core/reasoning/`, `core/intelligence/`, `agent/planner/`, `coding_engine.py`, `cyber_engine.py`) and `CentralIntelligenceRouter` pass 64 tests, implemented as deterministic heuristic/AST/symbolic/regex engines rather than learned neural capabilities. |
| **08** | Multimodal Intelligence | **PROTOTYPE** | Vision ViT patch extraction (`196x768`), PDF/DOCX/CSV parsing + prompt injection checks, OpenCV video sampling, and untrained PyTorch fusion layers (`multimodal_fusion.py`) work deterministically. **Audio STT** (`multimodal/audio/speech_recognition.py`) is an energy-VAD timestamp stub (`"[Speech segment ...]"`), and **TTS** (`speech_generation.py`) emits sine-wave formant tones. |
| **09** | Advanced Memory & Learning | **TESTED** | 8-layer memory architecture (`memory/`), SQLite WAL persistence, `MemorySecurityManager` secret scrubbing, conflict flagging without overwrite, hybrid BM25/recency scoring, and 10-stage offline `ControlledLearningPipeline` are genuine and tested (`tests/memory/`, `tests/learning/`). |
| **10** | Personal AI Integration | **IMPLEMENTED** *(Critical REST Bugs)* | Core Python modules (`PersonalAIController`, Linux `/proc` telemetry, PID shields, `FileSystemAssistant`, `TerminalCommandAdvisor`, `ApprovalManager`, `EmergencyShutdownController`) work cleanly. However, **REST endpoints `/api/v1/personal-ai/apps*` (`500`/`400`) and `/processes/terminate` with valid ticket (`500 TypeError`) crash** at runtime and lack API authentication. |
| **11** | API, Frontend & Deployment | **IMPLEMENTED** | **99 OpenAPI paths (113 operations)** + **3 WebSockets** (`/ws/v1/stream`, `/ws/v1/chat`, `/ws/v1/jarvis`), PBKDF2/SHA-256 auth (`security/auth.py`), and Docker/Nginx configs exist. **gRPC** (`api/grpc/service.py`) is pure-Python contract classes (no server). **Frontend** uses Warm Neutral UI (`#F4F0E8`), not Hacker-Style UI, and `_get_current_user` fails open to `ADMIN`. |
| **12** | Testing, Optimization & Release | **TESTED** | `tests/security/test_security_audit.py` (7 tests), `benchmark_performance.py` (`231.46 tok/s` in `benchmarks/performance_results.json`), `evaluate_ai_quality.py`, `backup_database.py`, `deploy_check.py` (code 0), and 72 docs in `docs/` are verified. |
| **13** | JARVIS-Style Conversational Assistant | **PROTOTYPE** | `jarvis/` modules, Migration 3 SQLite tables, 15 REST endpoints, `/ws/v1/jarvis`, `#view-jarvis` UI, and 19 tests pass with synthetic inputs. Critical gaps in audio-only wake-word, ephemeral master key, flat-sine anti-spoof bypass, `/interact` denial response keys, fake frontend mic/telemetry, and missing Hacker-Style UI prevent production readiness. |

---

## 4. Automated Test Discovery & Execution Results

Executed fresh against current `HEAD` (`63712ca`) on Linux (Python `3.14.8`, PyTorch `2.15.0+cpu`, `pytest 9.1.1`):

- **Total Discovered Tests (`pytest tests/ --collect-only -q`):** `349` (collected in `3.49s`)
- **Passed:** `349` (`100.0%`) in `17.37s`
- **Failed:** `0`
- **Skipped:** `0`
- **Collection Errors:** `0`
- **Test Coverage Tooling:** `coverage` / `pytest-cov` is **not installed** in the virtual environment (`ModuleNotFoundError: No module named 'coverage'`); code coverage percentage is **UNAVAILABLE**.

### Discovered Test Inventory by Directory

| Directory | Collected Tests | Outcome |
| :--- | :---: | :---: |
| `tests/api/` | 53 | 53 Passed |
| `tests/architecture/` | 4 | 4 Passed |
| `tests/configuration/` | 4 | 4 Passed |
| `tests/data_pipeline/` | 16 | 16 Passed |
| `tests/deployment/` | 7 | 7 Passed |
| `tests/infrastructure/` | 21 | 21 Passed |
| `tests/intelligence/` | 64 | 64 Passed |
| `tests/jarvis/` | 19 | 19 Passed |
| `tests/learning/` | 4 | 4 Passed |
| `tests/memory/` | 15 | 15 Passed |
| `tests/multimodal/` | 41 | 41 Passed |
| `tests/personal_ai/` | 23 | 23 Passed |
| `tests/security/` | 14 | 14 Passed |
| `tests/tokenizer/` | 13 | 13 Passed |
| `tests/training/` | 21 | 21 Passed |
| `tests/unit/` | 33 | 33 Passed |
| **Total** | **349** | **349 Passed (100%)** |

*(Note: `find` on `def test_` / `async def test_` reports 352 raw signatures because `pytest` parameterization/collection resolves to 349 collected test items in `tests/`.)*

---

## 5. Critical Verification Findings

### 5.1 Trained Foundation Model & Checkpoint Verification
1. **No Converged Model Exists:** Runtime `/api/v1/neural/generate` uses a randomly initialized `NeuralCore` (`d_model=128`, `n_layers=2`, `n_heads=4`, `vocab_size=512`, `1,312,902` parameters, `random_seed=404`). Outputs are deterministic pseudo-random token sequences.
2. **Smoke Pilot Runs Only:** All 5 directories in `training_runs/` (`run_1793986598`, `run_1794021902`, `run_1794023405`, `run_1794026496`, `run_1794027424`) executed **15 steps** on synthetic data (`221,760` parameters, `1,920` tokens total, `0.29s` runtime, `train_loss=6.17334`, `val_loss=6.26946`, `token_accuracy=0.0` — indistinguishable from uniform random $\ln(512) = 6.238$).
3. **Corrupt Best-Model Sidecar Checksum:** Running `scripts/inspect_checkpoint.py` on `training_runs/run_1794027424/checkpoints/`:
   - `checkpoint_step_0000010.pt`, `checkpoint_step_0000015.pt`, and `checkpoint_step_0000015_final.pt` pass SHA-256 verification.
   - `best_model.pt` **FAILS integrity verification** (`expected SHA 47011d91..., computed 1356d6a4...`).

### 5.2 Voice Assistant, Speaker Biometrics & Wake-Word Status
- **Wake-Word Detection (`jarvis/wake_word.py`):** Works for text/transcript hints (`"Hey Founders"`, `"हे फाउंडर्स"`), and gates out silent audio (`energy < effective_energy_cutoff`). However, **audio-only input without `transcript_hint` always returns `detected=False`** even on valid high-energy speech waveforms (`energy_level=0.23327`). There is no local acoustic keyword-spotting neural network.
- **Speaker Verification (`jarvis/voice_biometrics.py`):**
  - Uses a 32-dimensional handcrafted acoustic vector (autocorrelation F0 pitch, 16 linear FFT subbands `60–1200 Hz`, waveform statistics) rather than neural speaker embeddings. Tested primarily against synthetic modulated sine waves.
  - **Restart Data-Loss Defect:** Without `FOUNDERS_BIOMETRIC_KEY` set in the environment, `VoiceBiometricsEngine` creates an ephemeral `secrets.token_bytes(32)` per instance. Across server restarts, `_load_profiles_from_database()` catches decryption `Exception` silently and clears `_enrolled_cache`, causing every previously enrolled speaker to receive `ENROLLMENT_REQUIRED` upon verification.
  - **Anti-Spoof Bypass:** Unmodulated flat sine audio (`148 Hz`) passes `detect_liveness_and_anti_spoof()` with `liveness_score=0.85, is_spoof=False` and verifies at `99.4%` similarity.
  - **Threshold Persistence Bug:** `JarvisService.finalize_enrollment(..., verification_threshold=...)` modifies the threshold on the returned dataclass *after* DB insertion, leaving `0.72` stored in SQLite.
- **STT & TTS (`jarvis/speech_recognition.py`, `jarvis/speech_synthesis.py`):** Server-side STT relies on `context_transcription_hint` from browser `SpeechRecognition`; raw audio alone returns VAD segment timestamp stubs. TTS outputs concatenated sine-wave formant tones (`audio/wav`), not natural human voice speech.
- **Permission Boundary Integration:** `JarvisToolBridge` delegates through `PersonalAIController` and preserves `ApprovalManager` ticket gating (`requires_approval=True` for state-changing operations).

### 5.3 Frontend Status & Backend Communication Parity
- **Visual Design Mismatch:** [`frontend/public/index.html`](frontend/public/index.html), [`style.css`](frontend/public/style.css), and [`app.js`](frontend/public/app.js) implement the **Warm Neutral Design System** (`#F4F0E8`, `#FFFFFF`, `#E9E3D8`, `#343D35`, `#A58C70`) with a warm charcoal dark toggle (`#1D1C19`). **No Hacker-Style JARVIS Command Center UI exists.**
- **Route Parity:** Automated static scan confirmed all 54 REST URL strings and `/ws/v1/chat` referenced in `app.js` map to valid backend routes (`0` 404 mismatches). Notice `/ws/v1/jarvis` is not used by `app.js` (client uses HTTP `/api/v1/jarvis/interact` instead).
- **Broken / Simulated Frontend Behaviors:**
  1. **Fake Biometric Enrollment (`app.js:3015-3018`):** `recordEnrollSample()` ignores the microphone and generates `createSyntheticWavBytes(48000, 16000, 140 + index*10)`.
  2. **Biometrics Bypassed on Voice Chat (`app.js:2798-2802`):** `startJarvisListening()` captures both `SpeechRecognition` and `MediaRecorder` streams, but submits `sendJarvisTurn(transcript, null)` (`audioBase64=null`), skipping server voice verification.
  3. **Hardcoded Fake Guardian Vitals (`app.js:2766-2769`):** `#view-jarvis` polls `/health` for non-existent `tel.telemetry.host_cpu_pct` (CPU/RAM stay `--%`) and hardcodes `'142 GB'` disk and `'100% (AC)'` battery instead of reading `/api/v1/personal-ai/system/summary` (actual free disk is `40.59 GB`).
  4. **Simulated Waveform (`app.js:2692-2699`):** `initWaveformVisualizer()` animates mathematical sine waves (`jarvisAnalyser` is declared on line `2613` and unused).
  5. **Invalid HTML List Markup (`index.html:67-77`):** Missing `<ul class="nav-list">` before `activity` and `settings` sidebar items.

---

## 6. Security Audit Findings

| Security Domain | Finding | Severity | Verification Evidence |
| :--- | :--- | :---: | :--- |
| **API Authentication** | `_get_current_user()` silently falls back to `USR-operator` (`role="ADMIN"`) on missing/invalid Bearer tokens; `/api/v1/personal-ai/*` routes omit `Depends(_get_current_user)` completely. | **CRITICAL** | [`api/rest/routes.py#L2687-L2723`](api/rest/routes.py#L2687-L2723) |
| **Hardcoded Default Credentials** | Default ADMIN account bootstraps with hardcoded fallback password `"FoundersAI_2026!"` in source if env var is unset. | **HIGH** | [`security/auth.py#L81-L83`](security/auth.py#L81-L83) |
| **Voice Profile Encryption** | AES-256-GCM encryption is real (`AESGCM`), but ephemeral fallback `FOUNDERS_BIOMETRIC_KEY` destroys cross-restart decryption. | **HIGH** | [`jarvis/voice_biometrics.py#L61-L63`](jarvis/voice_biometrics.py#L61-L63) |
| **`.env` & Runtime Git Tracking** | `.env` is excluded and clean; **however**, `data/memory.db-shm` & `data/memory.db-wal` (which accumulate live SQLite transaction state) are tracked in Git (`63712ca`, `e0f2302`) because `.gitignore` omits `*.db-shm` / `*.db-wal`. | **MEDIUM** | [`.gitignore#L150-L152`](.gitignore#L150-L152), `git ls-files` |
| **Secret Scrubbing** | `MemorySecurityManager.scrub_secrets()` cleanly redacts `sk-`, `ghp_`, AWS `AKIA`, JWTs, passwords, and connection URIs across memory & filesystem reads. | **PASS** | `memory/security.py`, `tests/security/test_security_audit.py` |
| **Session Isolation & SQLi** | `AuthManager` uses PBKDF2-HMAC-SHA256 (`100k` iters) + SHA-256 token storage + constant-time `compare_digest`; `DatabaseManager` uses parameterized SQL with cross-user thread isolation. | **PASS** | `security/auth.py`, `core/conversation_manager.py` |
| **Localhost Binding & TLS** | Dev servers and `LocalAgentRuntime` enforce `127.0.0.1` binding (`0.0.0.0` rejected). **Docker production** binds `uvicorn` to `0.0.0.0` behind Nginx HTTP port `80` with **zero TLS/HTTPS configuration**. | **MEDIUM** | `personal_ai/runtime.py`, `nginx/nginx.conf` |
| **Filesystem Access Control** | `FileSystemAssistant._validate_path()` enforces `os.path.realpath` workspace confinement and blocks `.ssh/id_*`, `.env`, `/etc/shadow`. | **PASS** | `personal_ai/filesystem/file_assistant.py` |
| **Command & Process Restrictions** | `TerminalCommandAdvisor` blocks fork bombs, `rm -rf /`, `mkfs`, `dd`, `curl\|bash` and never executes commands automatically; `ProcessMonitor` shields PIDs `0, 1, 2, systemd, init, sshd`. | **PASS** | `personal_ai/terminal/command_advisor.py`, `process_monitor.py` |
| **Approval Tickets & Kill Switch** | Core `ApprovalManager` (single-use `TICK-...`, 300s TTL) and `EmergencyShutdownController` work in Python, **but REST `/processes/terminate` crashes when consuming a ticket** (`TypeError`), and `terminate_process` route returns `terminated=True` without calling OS `os.kill()`. | **HIGH** | [`api/rest/routes.py#L2134-L2149`](api/rest/routes.py#L2134-L2149) |
| **Prompt Injection Defense** | `security/sanitization.py` & `DocumentProcessor` scan and block common injection phrases cleanly via regex. | **PASS** *(Heuristic)* | `security/sanitization.py` |

---

## 7. Critical Blockers for Release Candidate v1.0

1. **Broken Personal AI REST Handlers (`500`/`400` Crashes):**
   - `GET /api/v1/personal-ai/apps`, `POST /apps/status`, and `POST /apps/launch` call undefined methods on `ApplicationManager`.
   - `POST /api/v1/personal-ai/processes/terminate` unpacks an `ApprovalTicket` dataclass as a 2-tuple when given a ticket (`500 TypeError`).
2. **Broken Authentication Enforcement:** `_get_current_user` fails open to `ADMIN` (`USR-operator`), and Personal AI routes expose workstation process/file/command endpoints without requiring authentication.
3. **JARVIS `/api/v1/jarvis/interact` Contract Bug:** Denied or standby `process_voice_turn()` payloads emit `assistant_response`/`audio_base64_uri` instead of `assistant_reply`/`audio_base64`, returning blank text & null audio to clients.
4. **Biometric Key Persistence & Liveness Failures:** Ephemeral master encryption key invalidates stored profiles on server restart, and unmodulated flat sine waves bypass anti-spoofing at `99.4%` similarity.
5. **Frontend Mic / Telemetry Defects & Design Requirement Mismatch:** Enrollment sends fake sine waves, voice turns drop recorded audio, proactive HUD hardcodes `142 GB` disk / `100% (AC)` battery, sidebar HTML has an unclosed/missing `<ul>`, and the requested **Hacker-Style JARVIS UI** does not exist.
6. **Corrupt `best_model.pt` Checksum & Tracked SQLite WAL Files:** `best_model.pt` fails SHA-256 verification across training runs, and live `data/memory.db-shm` / `data/memory.db-wal` files are committed in Git.

---

## 8. Production-Readiness Gaps

- **Model & Speech AI Capabilities:** Foundation LLM weights are un-pretrained; neural STT (`SpeechRecognitionEngine`), neural KWS (`WakeWordDetector`), neural TTS (`SpeechGenerationEngine`), and ECAPA-TDNN/x-vector speaker embeddings are absent.
- **Container Packaging Defects:** `Dockerfile.backend` pins `python:3.11-slim` while omitting `cryptography` (required by `jarvis/voice_biometrics.py`) from its `pip install` list, whereas local dev runs `Python 3.14.8`.
- **Transport Security (HTTPS/WSS):** `docker-compose.prod.yml` and `nginx/nginx.conf` expose plain HTTP on port `80` without TLS; browser microphone APIs (`getUserMedia`) require HTTPS on non-localhost hosts.
- **API Metadata & Coverage:** `/api/v1/phases/status` (`api/rest/routes.py:278`) is hardcoded to Phase 05; `pytest-cov` / coverage reporting is missing from test automation; `api/grpc/` has no running server process.

---

## 9. Recommended Next Actions (Prioritized Roadmap to RC v1.0)

1. **Step 02 — Critical Bug & Security Remediation (Mandatory Before RC v1.0):**
   - Fix `api/rest/routes.py`: align `ApplicationManager` method calls (`/apps*`), fix `consume_ticket()` handling in `/processes/terminate`, normalize `/api/v1/jarvis/interact` response keys, update `/api/v1/phases/status`, and enforce strict opt-in/token auth (remove open fallback to `ADMIN` on privileged routes).
   - Fix `jarvis/voice_biometrics.py` & `jarvis/service.py`: persist derived encryption key (or require configured `FOUNDERS_BIOMETRIC_KEY` / local keystore), harden flat-sine anti-spoofing, and persist `verification_threshold` in SQLite.
   - Untrack `data/memory.db-shm` and `data/memory.db-wal` and add `*.db-shm`, `*.db-wal` to `.gitignore`.
   - Update `Dockerfile.backend` dependencies (`cryptography`) and test container builds.
2. **Step 03 — Frontend Decision & Remediation:**
   - Either implement the requested **Hacker-Style JARVIS Command Center UI** (or dark command theme toggle) OR obtain formal stakeholder sign-off to keep Warm Neutral Minimalism.
   - Fix `frontend/public/app.js` and `index.html`: wire genuine browser `MediaRecorder` PCM/WAV capture for enrollment & verification, replace hardcoded `142 GB`/`100%` vitals with `/api/v1/personal-ai/system/summary`, wire live `AnalyserNode` waveform data, and fix the sidebar `<ul>` tag.
3. **Step 04 — Honest Capability Labeling vs. Real ML Integration:**
   - Clearly label un-pretrained `NeuralCore` and heuristic/formant speech/vision interfaces in UI & API responses, OR schedule cluster training (`Phase 06`) and offline open-weight/custom acoustic STT/TTS/speaker verification integration before calling v1.0 feature-complete.
4. **Step 05 — Re-Audit & Coverage Verification:**
   - Install `pytest-cov`, add regression tests for all bug fixes above (`/apps*`, `/processes/terminate` with ticket, restart biometric persistence, `/interact` denial response, auth rejection on 401), and re-verify before tagging RC v1.0.
