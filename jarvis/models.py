"""
404 FOUNDERS — JARVIS-Style Conversational Assistant Models
Defines core enumeration types, data transfer objects, state machine transitions,
tool registry schemas, permission levels, and verification contracts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set


class JarvisState(str, Enum):
    """Lifecycle state machine for the JARVIS conversational assistant."""
    STANDBY = "STANDBY"
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    WAKE_WORD_DETECTED = "WAKE_WORD_DETECTED"
    WAKE_DETECTED = "WAKE_DETECTED"
    VERIFYING_VOICE = "VERIFYING_VOICE"
    VERIFYING = "VERIFYING"
    ACTIVE = "ACTIVE"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"
    ACCESS_DENIED = "ACCESS_DENIED"
    ERROR = "ERROR"
    SHUTDOWN = "SHUTDOWN"


# Explicit state machine transition map supporting both canonical and friendly aliases
VALID_STATE_TRANSITIONS: Dict[JarvisState, Set[JarvisState]] = {
    JarvisState.STANDBY: {
        JarvisState.IDLE, JarvisState.LISTENING, JarvisState.WAKE_WORD_DETECTED,
        JarvisState.WAKE_DETECTED, JarvisState.VERIFYING_VOICE, JarvisState.VERIFYING,
        JarvisState.ACTIVE, JarvisState.PROCESSING, JarvisState.INTERRUPTED,
        JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.IDLE: {
        JarvisState.STANDBY, JarvisState.LISTENING, JarvisState.WAKE_WORD_DETECTED,
        JarvisState.WAKE_DETECTED, JarvisState.ACTIVE, JarvisState.PROCESSING,
        JarvisState.INTERRUPTED, JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.LISTENING: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.WAKE_WORD_DETECTED,
        JarvisState.WAKE_DETECTED, JarvisState.VERIFYING_VOICE, JarvisState.VERIFYING,
        JarvisState.PROCESSING, JarvisState.ACTIVE, JarvisState.INTERRUPTED,
        JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.WAKE_WORD_DETECTED: {
        JarvisState.VERIFYING_VOICE, JarvisState.VERIFYING, JarvisState.LISTENING,
        JarvisState.ACTIVE, JarvisState.PROCESSING, JarvisState.ACCESS_DENIED,
        JarvisState.INTERRUPTED, JarvisState.STANDBY, JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.WAKE_DETECTED: {
        JarvisState.VERIFYING, JarvisState.VERIFYING_VOICE, JarvisState.LISTENING,
        JarvisState.ACTIVE, JarvisState.PROCESSING, JarvisState.ACCESS_DENIED,
        JarvisState.INTERRUPTED, JarvisState.IDLE, JarvisState.STANDBY,
        JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.VERIFYING_VOICE: {
        JarvisState.LISTENING, JarvisState.ACTIVE, JarvisState.PROCESSING,
        JarvisState.ACCESS_DENIED, JarvisState.STANDBY, JarvisState.IDLE,
        JarvisState.INTERRUPTED, JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.VERIFYING: {
        JarvisState.ACTIVE, JarvisState.LISTENING, JarvisState.PROCESSING,
        JarvisState.ACCESS_DENIED, JarvisState.IDLE, JarvisState.STANDBY,
        JarvisState.INTERRUPTED, JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.ACTIVE: {
        JarvisState.LISTENING, JarvisState.PROCESSING, JarvisState.SPEAKING,
        JarvisState.INTERRUPTED, JarvisState.STANDBY, JarvisState.IDLE,
        JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.PROCESSING: {
        JarvisState.SPEAKING, JarvisState.STANDBY, JarvisState.IDLE,
        JarvisState.ACTIVE, JarvisState.INTERRUPTED, JarvisState.ACCESS_DENIED,
        JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.SPEAKING: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.LISTENING,
        JarvisState.ACTIVE, JarvisState.INTERRUPTED, JarvisState.ERROR,
        JarvisState.SHUTDOWN,
    },
    JarvisState.INTERRUPTED: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.LISTENING,
        JarvisState.ACTIVE, JarvisState.PROCESSING, JarvisState.SHUTDOWN,
    },
    JarvisState.ACCESS_DENIED: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.LISTENING,
        JarvisState.SPEAKING, JarvisState.ERROR, JarvisState.SHUTDOWN,
    },
    JarvisState.ERROR: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.LISTENING,
        JarvisState.INTERRUPTED, JarvisState.SHUTDOWN,
    },
    JarvisState.SHUTDOWN: {
        JarvisState.STANDBY, JarvisState.IDLE, JarvisState.LISTENING,
    },
}


def is_valid_state_transition(current: JarvisState, target: JarvisState) -> bool:
    """Validate whether transitioning between two assistant lifecycle states is permitted."""
    if current == target:
        return True
    return target in VALID_STATE_TRANSITIONS.get(current, set())


class JarvisPermissionLevel(str, Enum):
    """Normalized 5-tier permission classification for personal computer tools."""
    READ_ONLY = "READ_ONLY"
    LOW_RISK = "LOW_RISK"
    MEDIUM_RISK = "MEDIUM_RISK"
    HIGH_RISK = "HIGH_RISK"
    CRITICAL = "CRITICAL"


class SpeakerVerificationOutcome(str, Enum):
    """Exhaustive authentication verdicts for speaker voice verification."""
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    UNCERTAIN = "UNCERTAIN"
    SPOOF_SUSPECTED = "SPOOF_SUSPECTED"
    ENROLLMENT_REQUIRED = "ENROLLMENT_REQUIRED"


@dataclass
class WakeWordResult:
    """Outcome of wake phrase detection on streaming or chunked audio."""
    detected: bool
    wake_word: Optional[str]
    confidence: float
    timestamp: str
    energy_level: float = 0.0
    matched_subphrase: Optional[str] = None
    latency_ms: float = 0.5
    false_trigger_suppressed: bool = False

    @property
    def matched_phrase(self) -> Optional[str]:
        return self.matched_subphrase

    @property
    def energy(self) -> float:
        return self.energy_level

    @property
    def detection_latency_ms(self) -> float:
        return self.latency_ms


@dataclass
class VoiceSampleQuality:
    """Recording quality assessment for voice enrollment samples."""
    is_acceptable: bool
    snr_db: float
    duration_seconds: float
    rms_energy: float
    is_clipped: bool
    is_silent: bool
    rejection_reason: Optional[str] = None


@dataclass
class VoiceProfileData:
    """Registered speaker biometric representation without storing raw recordings."""
    profile_id: str
    user_id: str
    profile_name: str
    sample_count: int
    f0_mean_hz: float
    f0_std_hz: float
    spectral_centroid_hz: float
    embedding_dim: int
    verification_threshold: float = 0.75
    anti_spoofing_enabled: bool = True
    enrolled_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    is_active: bool = True
    is_production_grade: bool = False


@dataclass
class SpeakerVerificationVerdict:
    """Quantitative evaluation against enrolled voice profile."""
    outcome: SpeakerVerificationOutcome
    similarity_score: float
    confidence: float
    liveness_score: float
    is_spoof: bool
    user_id: Optional[str]
    reason: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    is_production_grade: bool = False
    evaluation_notice: str = (
        "SECURITY NOTICE: Speaker verification is probabilistic and experimental. "
        "Voice biometric authentication alone never authorizes destructive or privileged operations."
    )

    @property
    def is_live(self) -> bool:
        return not self.is_spoof

    @property
    def message(self) -> str:
        return self.reason


@dataclass
class JarvisToolDefinition:
    """Structured contract for a registered JARVIS personal-computer tool."""
    name: str
    description: str
    input_schema: Dict[str, Any]
    permission_level: JarvisPermissionLevel
    risk_classification: str
    requires_approval: bool
    requires_double_confirmation: bool = False
    allowlisted: bool = True
    category: str = "system"
    validator: Optional[Callable[[Dict[str, Any]], Tuple[bool, str]]] = None
    handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "permission_level": self.permission_level.value,
            "risk_classification": self.risk_classification,
            "requires_approval": self.requires_approval,
            "requires_double_confirmation": self.requires_double_confirmation,
            "allowlisted": self.allowlisted,
            "category": self.category,
        }


@dataclass
class ConversationTurn:
    """A single multi-turn interaction in the JARVIS conversational memory."""
    turn_id: str
    user_query: str
    assistant_response: str
    language: str
    tool_called: Optional[str] = None
    tool_result_summary: Optional[str] = None
    requires_approval: bool = False
    ticket_id: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    audio_base64_uri: Optional[str] = None
    is_uncertain: bool = False
    engines_used: List[str] = field(default_factory=list)


@dataclass
class ProactiveAlert:
    """Proactive system health notifications and operational guidance."""
    alert_id: str
    category: str
    severity: str
    title: str
    message: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    suggested_action: Optional[str] = None
    metric_value: Optional[float] = None
    threshold_value: Optional[float] = None
    is_dismissed: bool = False

    @property
    def alert_type(self) -> str:
        return self.category

    @property
    def spoken_announcement(self) -> str:
        return f"Attention: {self.title}. {self.message}"
