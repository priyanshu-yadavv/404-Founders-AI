# JARVIS Voice Setup & Calibration Guide (`docs/VOICE_SETUP.md`)

**System:** 404 FOUNDERS Phase 13  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Local Audio Environment Check

On Linux workstations, `WakeWordDetector.probe_audio_input_hardware()` checks `/proc/asound/cards` and `arecord -l`, while `JarvisTTSEngine.probe_audio_output_hardware()` checks `aplay -l`, `pyttsx3`, and `espeak-ng`.

Query live hardware & ASR/TTS readiness at any time:
```bash
curl -s http://127.0.0.1:8000/api/v1/jarvis/status | python3 -m json.tool
```

---

## 2. Browser Microphone & Speech Setup

The JARVIS Command Center (`#view-jarvis`) captures real 16kHz Mono 16-bit PCM WAV buffers directly in your browser using:
- `navigator.mediaDevices.getUserMedia({ audio: true })`
- Web Audio `AudioContext` + `AnalyserNode` (live green/cyan oscilloscope visualizer)
- `window.SpeechRecognition || window.webkitSpeechRecognition` for live browser transcript hints when offline `vosk` / `faster_whisper` weights are not installed.

### Requirements for Best Results
1. Open the dashboard over `http://127.0.0.1:5173` or `http://localhost:5173` (Chromium/Chrome/Edge treats `localhost` as a secure context allowing `getUserMedia`).
2. Allow microphone permissions when prompted by the browser.
3. If using a headless environment or denying mic permission, the HUD honestly displays an error notice and switches cleanly to the text command bar (`txtJarvisQuery`).

---

## 3. Enrolling "Only My Voice" (3-Step Wizard)

1. Open **JARVIS Voice** in the sidebar -> click **ENROLL VOICE** (`#btnOpenEnrollModal`).
2. Record 3 real 2.5-second microphone utterances:
   - Sample 1: *"Hey Founders, verify my voice profile"*
   - Sample 2: *"Intelligence Without Boundaries"*
   - Sample 3: *"Activate secure workstation assistant"*
3. Backend validates each WAV buffer (`duration >= 0.8s`, `SNR >= 10.0 dB`, non-clipped).
4. Adjust the similarity threshold slider (`0.60` – `0.90`, default `0.75`) and anti-spoofing toggle, then click **ENCRYPT & ACTIVATE PROFILE**.
5. Your 32-dim embedding + threshold + anti-spoofing config are encrypted via AES-256-GCM and stored in SQLite (`data/memory.db`). Click **REVOKE PROFILE** anytime to wipe active templates.

---

## 4. Persistent Encryption Key Configuration

For production or container restarts, explicitly set a 32-byte base64 key in the environment before starting the server:
```bash
export FOUNDERS_BIOMETRIC_KEY="$(python3 -c 'import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
```
If unset, `VoiceBiometricsEngine` automatically creates and persists `data/.jarvis_biometric.key` with strict `0600` POSIX permissions (ignored by `.gitignore`) so enrolled voice profiles survive restarts cleanly.
