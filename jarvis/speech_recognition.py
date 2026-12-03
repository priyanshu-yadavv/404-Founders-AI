"""
404 FOUNDERS — Real-Time Conversational Speech Recognition (STT) Pipeline
Provides multi-lingual transcription interfaces supporting English, Hindi (Devanagari),
and Hinglish, with streaming chunk ingestion, voice activity detection, silence/noise
filtering, editable sensitive-command review flags, and pluggable backend interfaces.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import importlib.util
import re
from typing import Any, Dict, List, Optional

from multimodal.audio.audio_processor import AudioProcessor
from multimodal.audio.speech_recognition import SpeechRecognitionEngine, SpeechRecognitionResult, SpeechSegment


@dataclass
class JarvisTranscriptionResult:
    """Consolidated speech recognition output for conversational turns."""
    text: str
    detected_language: str  # "en", "hi", "hinglish", "multilingual"
    confidence: float
    duration_seconds: float
    is_final: bool
    segments: List[SpeechSegment]
    backend_used: str = "acoustic_vad_hybrid"
    is_silence: bool = False
    snr_db: float = 0.0
    requires_sensitive_review: bool = False
    matched_wake_phrase: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class JarvisSTTEngine:
    """
    JARVIS Speech-to-Text Pipeline.
    Probes optional local ASR engines (vosk / faster_whisper) cleanly while supporting
    browser Web Speech API hybrid transcripts and deterministic acoustic VAD fallback.
    """

    HINGLISH_VOCABULARY = {
        "karo", "kholo", "chalao", "dikhao", "batao", "kaise", "kyun", "kitna",
        "hai", "ho", "mera", "meri", "laptop", "pc", "kaafi", "zyada", "chal",
        "raha", "rahi", "slow", "fast", "band", "shuru", "ruk", "suno", "theek",
        "aur", "kya", "kitni", "mera", "system", "mein", "chala",
    }

    SENSITIVE_KEYWORDS = {"kill", "terminate", "delete", "remove", "rm", "shutdown", "sudo", "launch", "open"}
    HINDI_DEVANAGARI_RANGE = (0x0900, 0x097F)

    def __init__(
        self,
        base_stt_engine: Optional[SpeechRecognitionEngine] = None,
        audio_processor: Optional[AudioProcessor] = None,
    ) -> None:
        self.audio_processor = audio_processor or AudioProcessor()
        self.base_engine = base_stt_engine or SpeechRecognitionEngine(audio_processor=self.audio_processor)
        self._has_vosk = importlib.util.find_spec("vosk") is not None
        self._has_whisper = importlib.util.find_spec("faster_whisper") is not None

    def get_backend_status(self) -> Dict[str, Any]:
        """Report honest local ASR backend capabilities."""
        return {
            "vosk_installed": self._has_vosk,
            "faster_whisper_installed": self._has_whisper,
            "browser_web_speech_supported": True,
            "vad_active": True,
            "active_fallback": "web_speech_hybrid + acoustic_vad",
            "limitation_notice": (
                "Full offline acoustic-to-phoneme weights (Vosk/Whisper) are not installed locally; "
                "microphone voice transcription combines server-side acoustic VAD with browser Web Speech API "
                "or typed command text."
                if not (self._has_vosk or self._has_whisper)
                else "Local neural/HMM ASR backend available."
            ),
        }

    def identify_language(self, text: str) -> str:
        """Identify whether transcript contains English, Hindi (Devanagari), or Hinglish."""
        if not text:
            return "en"

        if any(self.HINDI_DEVANAGARI_RANGE[0] <= ord(c) <= self.HINDI_DEVANAGARI_RANGE[1] for c in text):
            return "hi"

        words = set(re.findall(r"\b[a-zA-Z]+\b", text.lower()))
        if len(words.intersection(self.HINGLISH_VOCABULARY)) >= 1:
            return "hinglish"

        return "en"

    def needs_sensitive_confirmation(self, text: str) -> bool:
        """Flag transcriptions containing mutating/destructive intent keywords for user review."""
        words = set(re.findall(r"\b[a-zA-Z]+\b", (text or "").lower()))
        return bool(words.intersection(self.SENSITIVE_KEYWORDS))

    def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        language_hint: Optional[str] = None,
        context_transcription_hint: Optional[str] = None,
        sample_rate: int = 16000,
        **kwargs: Any,
    ) -> JarvisTranscriptionResult:
        """Transcribe audio bytes or reconcile acoustic VAD with browser recognition hint."""
        if "context_hint" in kwargs and not context_transcription_hint:
            context_transcription_hint = kwargs["context_hint"]

        if not audio_bytes or len(audio_bytes) < 44:
            if context_transcription_hint and context_transcription_hint.strip():
                raw = context_transcription_hint.strip()
                lang = language_hint or self.identify_language(raw)
                return JarvisTranscriptionResult(
                    text=raw,
                    detected_language=lang,
                    confidence=0.92,
                    duration_seconds=0.0,
                    is_final=True,
                    segments=[],
                    backend_used="web_speech_hybrid",
                    requires_sensitive_review=self.needs_sensitive_confirmation(raw),
                )
            return JarvisTranscriptionResult(
                text="",
                detected_language="en",
                confidence=0.0,
                duration_seconds=0.0,
                is_final=True,
                segments=[],
                is_silence=True,
            )

        meta, waveform = self.audio_processor.parse_wav(audio_bytes)
        features = self.audio_processor.compute_features(waveform, meta.sample_rate)
        intervals = self.base_engine.detect_voice_activity(waveform, meta.sample_rate)

        if features.is_silent and not (context_transcription_hint and context_transcription_hint.strip()):
            return JarvisTranscriptionResult(
                text="",
                detected_language=language_hint or "en",
                confidence=0.0,
                duration_seconds=meta.duration_seconds,
                is_final=True,
                segments=[],
                backend_used="acoustic_vad",
                is_silence=True,
                snr_db=round(features.estimated_snr_db, 2),
            )

        if context_transcription_hint and context_transcription_hint.strip():
            raw_text = context_transcription_hint.strip()
            detected_lang = self.identify_language(raw_text)
            confidence = 0.95
            backend_used = "web_speech_hybrid"
        else:
            base_res: SpeechRecognitionResult = self.base_engine.transcribe(audio_bytes, language_hint=language_hint)
            raw_text = base_res.full_transcript
            detected_lang = language_hint or base_res.detected_language
            confidence = base_res.overall_confidence
            backend_used = "acoustic_vad_only_no_asr_weights"

        segments: List[SpeechSegment] = []
        if intervals:
            for idx, (st, et) in enumerate(intervals):
                segments.append(
                    SpeechSegment(
                        segment_id=idx + 1,
                        start_time_seconds=st,
                        end_time_seconds=et,
                        transcript=raw_text if len(intervals) == 1 else f"Segment {idx + 1}",
                        confidence=confidence,
                        language=detected_lang,
                    )
                )
        else:
            segments.append(
                SpeechSegment(
                    segment_id=1,
                    start_time_seconds=0.0,
                    end_time_seconds=meta.duration_seconds,
                    transcript=raw_text,
                    confidence=confidence,
                    language=detected_lang,
                )
            )

        return JarvisTranscriptionResult(
            text=raw_text,
            detected_language=detected_lang,
            confidence=round(confidence, 2),
            duration_seconds=meta.duration_seconds,
            is_final=True,
            segments=segments,
            backend_used=backend_used,
            is_silence=features.is_silent,
            snr_db=round(features.estimated_snr_db, 2),
            requires_sensitive_review=self.needs_sensitive_confirmation(raw_text),
        )

    def process_streaming_chunk(
        self,
        audio_chunk: bytes,
        is_last_chunk: bool = False,
    ) -> JarvisTranscriptionResult:
        """Process streaming chunk and mark is_final according to chunk boundary."""
        res = self.transcribe_audio_bytes(audio_chunk)
        res.is_final = is_last_chunk
        return res

    detect_language = identify_language
    transcribe = transcribe_audio_bytes
