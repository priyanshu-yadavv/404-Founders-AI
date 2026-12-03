"""
404 FOUNDERS — Natural Speech Generation (TTS) Engine
Provides speech synthesis coordination for English, Hindi, and Hinglish.
Features configurable speaking speed, volume, baseline pitch, sentence pacing,
speech queue management, audio-device probing, graceful fallback when neural TTS
weights are unavailable, and barge-in interruption.

STRICT INVARIANTS:
1. Original 404 FOUNDERS voice identity.
2. Operates entirely offline without cloud speech dependencies.
"""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import re
import shutil
import struct
import subprocess
from typing import Any, Deque, Dict, List, Optional

from multimodal.audio.speech_generation import SpeechGenerationEngine, VoiceConfig


@dataclass
class JarvisSpeechOutput:
    """Consolidated speech synthesis output for JARVIS verbal responses."""
    text: str
    language: str
    voice_id: str
    duration_seconds: float
    sample_rate: int
    audio_bytes: bytes
    audio_base64_uri: str
    sentence_count: int
    volume: float = 0.85
    is_interrupted: bool = False
    audio_format: str = "audio/wav"
    backend_used: str = "formant_synth_and_browser_tts"

    @property
    def audio_base64(self) -> str:
        return base64.b64encode(self.audio_bytes).decode("utf-8")


@dataclass
class SpeechQueueItem:
    """Queued TTS utterance entry."""
    item_id: str
    text: str
    voice_id: str
    language: str
    speed: float
    volume: float
    created_at: str


class JarvisTTSEngine:
    """
    JARVIS Conversational Speech Synthesis Engine.
    Coordinates formant waveform synthesis, playback queueing, volume/speed controls,
    device probing, and instantaneous barge-in interruption.
    """

    VOICE_PRESETS: Dict[str, VoiceConfig] = {
        "founders_calm": VoiceConfig(
            voice_id="founders_calm",
            language="en",
            pitch_hz=210.0,
            speed_factor=1.0,
            sample_rate=16000,
            volume=0.85,
        ),
        "founders_hindi": VoiceConfig(
            voice_id="founders_hindi",
            language="hi",
            pitch_hz=215.0,
            speed_factor=1.0,
            sample_rate=16000,
            volume=0.85,
        ),
        "founders_fast": VoiceConfig(
            voice_id="founders_fast",
            language="en",
            pitch_hz=220.0,
            speed_factor=1.25,
            sample_rate=16000,
            volume=0.85,
        ),
    }

    def __init__(self, base_engine: Optional[SpeechGenerationEngine] = None) -> None:
        self.base_engine = base_engine or SpeechGenerationEngine()
        self._is_interrupted = False
        self._is_enabled = True
        self._default_volume = 0.85
        self._default_speed = 1.0
        self._queue: Deque[SpeechQueueItem] = deque(maxlen=25)
        self._queue_seq = 0
        self._has_pyttsx3 = importlib.util.find_spec("pyttsx3") is not None
        self._has_espeak = bool(shutil.which("espeak-ng") or shutil.which("espeak"))
        self._has_aplay = bool(shutil.which("aplay"))

    def probe_audio_output_hardware(self) -> Dict[str, Any]:
        """Inspect host playback capabilities safely."""
        playback_devices: List[str] = []
        aplay_bin = shutil.which("aplay")
        if aplay_bin:
            try:
                proc = subprocess.run([aplay_bin, "-l"], capture_output=True, text=True, timeout=2.0)
                for line in proc.stdout.splitlines():
                    if line.strip().startswith("card "):
                        playback_devices.append(line.strip())
            except Exception:
                pass

        return {
            "enabled": self._is_enabled,
            "volume": self._default_volume,
            "speed": self._default_speed,
            "pyttsx3_installed": self._has_pyttsx3,
            "espeak_installed": self._has_espeak,
            "aplay_available": self._has_aplay,
            "playback_devices": playback_devices,
            "browser_speech_synthesis_supported": True,
            "queue_length": len(self._queue),
        }

    def set_enabled(self, enabled: bool) -> bool:
        self._is_enabled = bool(enabled)
        if not self._is_enabled:
            self.interrupt()
        return self._is_enabled

    def set_volume(self, volume: float) -> float:
        self._default_volume = max(0.0, min(1.0, float(volume)))
        return self._default_volume

    def set_speed(self, speed: float) -> float:
        self._default_speed = max(0.5, min(2.0, float(speed)))
        return self._default_speed

    def reset_interrupt(self) -> None:
        self._is_interrupted = False

    def interrupt(self) -> None:
        """Trigger immediate barge-in interrupt and clear pending queued speech."""
        self._is_interrupted = True
        self._queue.clear()

    def enqueue_speech(
        self,
        text: str,
        voice_id: str = "founders_calm",
        language: str = "en",
        speed: Optional[float] = None,
        volume: Optional[float] = None,
    ) -> SpeechQueueItem:
        """Queue speech response for sequential playback."""
        self._queue_seq += 1
        item = SpeechQueueItem(
            item_id=f"tts_{self._queue_seq}",
            text=text,
            voice_id=voice_id,
            language=language,
            speed=speed if speed is not None else self._default_speed,
            volume=volume if volume is not None else self._default_volume,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._queue.append(item)
        return item

    def pop_queued_speech(self) -> Optional[JarvisSpeechOutput]:
        """Dequeue and synthesize next pending utterance."""
        if not self._queue:
            return None
        item = self._queue.popleft()
        return self.synthesize_response(
            text=item.text,
            voice_id=item.voice_id,
            speed_factor=item.speed,
            volume=item.volume,
            language=item.language,
        )

    def clear_queue(self) -> int:
        cnt = len(self._queue)
        self._queue.clear()
        return cnt

    @property
    def queue_size(self) -> int:
        return len(self._queue)

    def split_sentences(self, text: str) -> List[str]:
        """Split input response into clean sentences for natural acoustic pacing."""
        raw_parts = re.split(r"([.!?।\n]+)", text)
        sentences: List[str] = []
        current = ""

        for part in raw_parts:
            current += part
            if re.search(r"[.!?।\n]+", part):
                stripped = current.strip()
                if stripped:
                    sentences.append(stripped)
                current = ""

        if current.strip():
            sentences.append(current.strip())

        return sentences if sentences else [text.strip()]

    def generate_silence_bytes(self, duration_sec: float = 0.15, sample_rate: int = 16000) -> bytes:
        num_frames = int(duration_sec * sample_rate)
        return struct.pack(f"<{num_frames}h", *([0] * num_frames))

    def synthesize_response(
        self,
        text: str,
        voice_id: str = "founders_calm",
        speed_factor: float = 1.0,
        pitch_hz: Optional[float] = None,
        language: Optional[str] = None,
        speed: Optional[float] = None,
        pitch: Optional[float] = None,
        volume: Optional[float] = None,
    ) -> JarvisSpeechOutput:
        """Synthesize assistant text into WAV audio bytes with speed, pitch, and volume controls."""
        self.reset_interrupt()

        if speed is not None:
            speed_factor = speed
        elif speed_factor == 1.0:
            speed_factor = self._default_speed

        if pitch is not None and pitch_hz is None:
            pitch_hz = 200.0 * pitch

        eff_volume = max(0.0, min(1.0, volume if volume is not None else self._default_volume))

        if not text or not text.strip() or not self._is_enabled or eff_volume == 0.0:
            empty_wav, _ = self.base_engine.synthesize_wav_bytes("")
            b64_uri = f"data:audio/wav;base64,{base64.b64encode(empty_wav).decode('utf-8')}"
            return JarvisSpeechOutput(
                text=text or "",
                language=language or "en",
                voice_id=voice_id,
                duration_seconds=0.0,
                sample_rate=16000,
                audio_bytes=empty_wav,
                audio_base64_uri=b64_uri,
                sentence_count=0,
                volume=eff_volume,
                backend_used="muted_or_empty" if not self._is_enabled else "formant_synth",
            )

        effective_lang = language or ("hi" if any(0x0900 <= ord(c) <= 0x097F for c in text) else "en")
        preset_key = "founders_hindi" if effective_lang == "hi" else voice_id
        config = self.VOICE_PRESETS.get(preset_key, self.VOICE_PRESETS["founders_calm"])

        cfg = VoiceConfig(
            voice_id=config.voice_id,
            language=effective_lang,
            pitch_hz=pitch_hz if pitch_hz is not None else config.pitch_hz,
            speed_factor=speed_factor if speed_factor != 1.0 else config.speed_factor,
            sample_rate=config.sample_rate,
            volume=eff_volume,
        )

        sentences = self.split_sentences(text)
        pcm_chunks: List[bytes] = []
        total_duration = 0.0

        for s_idx, sentence in enumerate(sentences):
            if self._is_interrupted:
                break

            wav_bytes, dur = self.base_engine.synthesize_wav_bytes(sentence, config=cfg)
            if len(wav_bytes) > 44:
                pcm_chunks.append(wav_bytes[44:])
                total_duration += dur

            if s_idx < len(sentences) - 1 and not self._is_interrupted:
                pause_bytes = self.generate_silence_bytes(duration_sec=0.12, sample_rate=cfg.sample_rate)
                pcm_chunks.append(pause_bytes)
                total_duration += 0.12

        combined_pcm = b"".join(pcm_chunks)
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF",
            36 + len(combined_pcm),
            b"WAVE",
            b"fmt ",
            16,
            1,
            1,
            cfg.sample_rate,
            cfg.sample_rate * 2,
            2,
            16,
            b"data",
            len(combined_pcm),
        )
        final_wav = header + combined_pcm
        b64_uri = f"data:audio/wav;base64,{base64.b64encode(final_wav).decode('utf-8')}"

        return JarvisSpeechOutput(
            text=text,
            language=effective_lang,
            voice_id=cfg.voice_id,
            duration_seconds=round(total_duration, 3),
            sample_rate=cfg.sample_rate,
            audio_bytes=final_wav,
            audio_base64_uri=b64_uri,
            sentence_count=len(sentences),
            volume=eff_volume,
            is_interrupted=self._is_interrupted,
            backend_used="formant_synth_and_browser_tts",
        )

    synthesize = synthesize_response
