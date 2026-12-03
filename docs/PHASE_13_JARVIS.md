# Phase 13 — 404 FOUNDERS JARVIS: Complete Implementation Guide

**Project:** 404 FOUNDERS  
**Assistant:** JARVIS  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Overview

Phase 13 delivers **JARVIS**, a voice-first, bilingual/trilingual (English, Hindi, Hinglish) local AI assistant integrated directly into the 404 FOUNDERS platform. JARVIS connects:

- **Voice Lifecycle & Hardware Awareness:** Start/Stop control, wake-word detection (`jarvis/wake_word.py`), audio device probing (`/proc/asound/cards` and `arecord -l`), and sensitivity/mute controls.
- **Speaker Identity ("Only My Voice"):** 32-dimensional spectral/formant voice embedding extraction encrypted at rest with persistent AES-256-GCM keys (`FOUNDERS_BIOMETRIC_KEY` or `0600` local key file `data/.jarvis_biometric.key`), DB threshold persistence, and single-frequency anti-spoofing checks (`jarvis/voice_biometrics.py`).
- **Speech Recognition & Synthesis:** Hybrid Web Speech API + server-side acoustic VAD (`jarvis/speech_recognition.py`) with silence rejection, explicit `vosk` / `faster_whisper` backend probing, sensitive-command review flags, formant WAV synthesis + playback queuing (`jarvis/speech_synthesis.py`), and instantaneous barge-in interrupt.
- **5-Tier Structured Tool Registry:** 13 allowlisted Personal AI tools in `JarvisToolRegistry` (`jarvis/tool_bridge.py`) bridging conversational intents and direct tool execution to `PersonalAIController`.
- **Cognitive Intelligence & Context:** Routes non-OS queries through `CentralIntelligenceRouter` (12 specialized engines) and persists conversation turn memory in `ShortTermMemory` and SQLite (`jarvis/conversation_engine.py`, `jarvis/service.py`).
- **Hacker-Style Command Center HUD:** Strictly scoped `#view-jarvis` dark cybernetic command interface (`#080B0A`, `#0D1412`, `#111B17`, `#39FF88`, `#00D9FF`, `#E8F5ED`, `#82958A`, `#20382C`) preserving the Warm Neutral UI (`#F4F0E8`) across all other views.

---

## 2. Implemented Endpoints & WebSocket Gateway

| Endpoint / Protocol | Purpose |
|---|---|
| `GET /api/v1/jarvis/status` | Holistic wake-word, STT/TTS backend, biometric profile, emergency & proactive state |
| `POST /api/v1/jarvis/start` / `/stop` | Assistant lifecycle and wake-word listener activation |
| `POST /api/v1/jarvis/wake-word` | Run wake-word detection on PCM audio or text hint |
| `POST /api/v1/jarvis/wake-word/config` | Configure sensitivity, mute, enabled state, wake phrases, or mic device |
| `POST /api/v1/jarvis/enroll/sample` | Validate and buffer 16kHz PCM voice sample (SNR >= 10 dB, duration >= 0.8s) |
| `POST /api/v1/jarvis/enroll/finalize` | Generate 32-dim profile embedding, persist threshold/anti-spoof settings, AES-256-GCM encrypt |
| `GET` / `DELETE /api/v1/jarvis/profile` | Inspect enrollment status or revoke biometric profile |
| `POST /api/v1/jarvis/verify` | Verify speaker audio against enrolled profile with anti-spoofing check |
| `POST /api/v1/jarvis/transcribe` | Acoustic VAD + Web Speech hybrid transcription & language detection (`en`/`hi`/`hinglish`) |
| `POST /api/v1/jarvis/synthesize` | Synthesize configurable speech audio (`founders_calm`, `founders_hindi`, `founders_fast`) |
| `POST /api/v1/jarvis/interact` | Full conversational voice/text turn with tool execution & ticket creation |
| `POST /api/v1/jarvis/interrupt` | Immediate barge-in stop clearing active playback and pending TTS queue |
| `GET` / `DELETE /api/v1/jarvis/history` | Inspect or clear session conversation turn history |
| `GET /api/v1/jarvis/tools` | List all 13 allowlisted JARVIS tools with JSON input schemas & 5-tier levels |
| `POST /api/v1/jarvis/tools/execute` | Validate arguments & execute allowlisted tools under 5-tier approval gating |
| `POST /api/v1/jarvis/approvals/{ticket_id}/decision` | Operator UI/REST decision endpoint to approve or reject pending tickets |
| `GET /api/v1/jarvis/activity` | Retrieve SQLite voice audit events and recent wake-word detection history |
| `POST /api/v1/jarvis/emergency-stop` / `/emergency-reset` | Global kill switch halting voice, wake-word, and Personal AI execution |
| `GET /api/v1/jarvis/proactive/alerts` & `POST /config` & `/dismiss` | Hardware/workspace/approval alerts with quiet hours persistence |
| `WS /ws/v1/jarvis` | Bi-directional real-time WebSocket stream with optional `?token=` auth check (`1008` close on invalid token) |

---

## 3. Verified Limitations & Honest Boundaries

1. **No Pretrained Offline ASR or Neural TTS Weights Bundled:** Neither `vosk`, `faster_whisper`, `pyttsx3`, nor `espeak-ng` is installed in the current environment (`get_backend_status()` reports this honestly). Voice chat relies on browser Web Speech API transcripts paired with 16kHz Web Audio PCM capture (`navigator.mediaDevices.getUserMedia`), or typed commands.
2. **Experimental Speaker Biometrics:** Uses deterministic 32-dimensional FFT formant subband + F0 features rather than deep neural speaker d-vectors/x-vectors (`is_production_grade=False`). Suitable for convenience/prototype gating, never as the sole factor for destructive OS actions.
3. **Random-Weight NeuralCore:** `NeuralCore` operates with random initialization (`training_runs/` contains 15-step synthetic pilot runs of 1,920 tokens). Conversational intelligence relies cleanly on `CentralIntelligenceRouter` deterministic engines + `PersonalAIController` tools.
