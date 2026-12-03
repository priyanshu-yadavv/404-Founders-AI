# JARVIS Troubleshooting Guide (`docs/JARVIS_TROUBLESHOOTING.md`)

**System:** 404 FOUNDERS Phase 13  
**Tagline:** Intelligence Without Boundaries.

---

## 1. Microphone Capture Unavailable in Browser
- **Symptom:** HUD displays `Audio Input: Browser WebAudio microphone` and clicking **TAP ORB** shows `Microphone unavailable: Permission denied` or `navigator.mediaDevices.getUserMedia API is not supported`.
- **Cause:** Browser blocked mic access or dashboard was accessed over an insecure non-localhost HTTP origin (`http://192.168.x.x` instead of `http://127.0.0.1:5173` or `http://localhost:5173`).
- **Fix:** Access via `http://127.0.0.1:5173` or `http://localhost:5173` and grant microphone permissions, or use the text command bar (`#txtJarvisQuery`).

## 2. Offline Speech Recognition Reports `WEB_SPEECH + VAD` Instead of Offline Model
- **Symptom:** HUD ASR badge says `WEB_SPEECH + VAD`, or submitting raw WAV bytes without a text transcript returns empty/no spoken command.
- **Cause:** Local ASR model weights (`vosk` or `faster_whisper`) are not installed in `.venv` (`get_backend_status()` reports `vosk_installed: false, faster_whisper_installed: false`).
- **Fix:** Use a Chromium/Chrome browser on localhost (Web Speech API supplies transcripts alongside recorded WAV bytes) or type in `#txtJarvisQuery`. For full offline dictation without a browser, install `vosk` or `faster_whisper` plus model weights locally.

## 3. Enrolled Voice Profile Fails With `SPOOF_SUSPECTED`
- **Symptom:** Verification rejects audio even from the operator.
- **Cause:** Background tone / test sine wave lacks harmonic variation (`single_tone_concentration > 0.96` & `env_std < 0.01`) or microphone input is clipped/too quiet.
- **Fix:** Re-enroll 3 clear spoken utterances in a quiet environment (duration >= 1.5s, SNR >= 10 dB). Never feed pure single-frequency synthetic test tones into an anti-spoof-enabled profile.

## 4. `401 Unauthorized` on API Calls or WebSocket Code `1008`
- **Symptom:** REST calls return `401 Unauthorized` or `/ws/v1/jarvis` closes immediately.
- **Cause:** An expired or invalid `404_founders_token` is saved in `localStorage` (`Authorization: Bearer ...` / `?token=`), or `FOUNDERS_REQUIRE_AUTH=true` is active without logging in first.
- **Fix:** Re-authenticate via `POST /api/v1/auth/login` or Settings -> Account in the UI, or clear stale `localStorage.removeItem('404_founders_token')` in local single-operator dev mode.

## 5. JARVIS Stuck in `SHUTDOWN` State
- **Symptom:** Commands reply `JARVIS assistant is currently shut down` and tool execution raises `SecurityViolationError`.
- **Cause:** `EMERGENCY STOP` was triggered.
- **Fix:** Open **PERMISSIONS & TOOLS** (`#btnOpenPermissionModal`) and click **RESET EMERGENCY STOP**, or `POST /api/v1/jarvis/emergency-reset`.
