"""
404 FOUNDERS — Unified JARVIS Service Orchestrator
Coordinates assistant lifecycle (start/stop/shutdown), wake-word detection,
voice biometrics, speech processing, conversational memory, tool registry & approvals,
proactive assistance, and SQLite database persistence.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
import uuid

from core.conversation_manager import ActivityLogManager, ConversationManager
from core.intelligence.central_router import CentralIntelligenceRouter
from database.connection import DatabaseManager
from jarvis.conversation_engine import JarvisConversationEngine
from jarvis.models import (
    JarvisState,
    ProactiveAlert,
    SpeakerVerificationVerdict,
    VoiceProfileData,
    VoiceSampleQuality,
)
from jarvis.proactive import ALL_PROACTIVE_CATEGORIES, ProactiveAssistanceEngine, ProactiveConfig
from jarvis.speech_recognition import JarvisSTTEngine
from jarvis.speech_synthesis import JarvisTTSEngine
from jarvis.tool_bridge import JarvisToolBridge, ToolExecutionResult
from jarvis.voice_biometrics import VoiceBiometricsEngine
from jarvis.wake_word import WakeWordDetector
from memory.short_term.short_term_memory import ShortTermMemory
from personal_ai.controller import PersonalAIController


class JarvisService:
    """
    Central JARVIS Service.
    Singleton orchestrator managing voice sessions, persistent biometrics in SQLite,
    proactive background alerts, structured tool execution, and conversation lifecycle.
    """

    _instance: Optional["JarvisService"] = None

    def __init__(
        self,
        db_manager: Optional[DatabaseManager] = None,
        personal_ai_controller: Optional[PersonalAIController] = None,
        central_router: Optional[CentralIntelligenceRouter] = None,
        autonomous_orchestrator: Optional[Any] = None,
    ) -> None:
        self.db = db_manager or DatabaseManager.get_instance()
        self.pai_controller = personal_ai_controller or PersonalAIController()
        self.central_router = central_router or CentralIntelligenceRouter()
        self.short_term_memory = ShortTermMemory(self.db)
        self.conversation_mgr = ConversationManager(self.db)
        self.activity_mgr = ActivityLogManager(self.db)

        if autonomous_orchestrator is not None:
            self.orchestrator = autonomous_orchestrator
        else:
            from agent.execution.orchestrator import AutonomousOrchestrator
            self.orchestrator = AutonomousOrchestrator(
                db_manager=self.db,
                controller=self.pai_controller,
                central_router=self.central_router,
            )

        self.wake_detector = WakeWordDetector()
        self.biometrics = VoiceBiometricsEngine()
        self.stt = JarvisSTTEngine()
        self.tts = JarvisTTSEngine()
        self.tool_bridge = JarvisToolBridge(controller=self.pai_controller)
        self.conversation_engine = JarvisConversationEngine(
            wake_detector=self.wake_detector,
            biometrics_engine=self.biometrics,
            stt_engine=self.stt,
            tts_engine=self.tts,
            tool_bridge=self.tool_bridge,
            central_router=self.central_router,
            short_term_memory=self.short_term_memory,
            autonomous_orchestrator=self.orchestrator,
        )
        self.proactive_engine = ProactiveAssistanceEngine(
            system_info_provider=self.pai_controller.system_info,
            repo_assistant=self.pai_controller.repo_assistant,
            approval_manager=self.pai_controller.approval_mgr,
        )

        self._enrollment_buffers: Dict[str, List[bytes]] = {}
        self._assistant_running = False
        self._load_profiles_from_database()
        self._load_proactive_settings_from_db("USR-operator")

    @classmethod
    def get_instance(
        cls,
        db_manager: Optional[DatabaseManager] = None,
        personal_ai_controller: Optional[PersonalAIController] = None,
        central_router: Optional[CentralIntelligenceRouter] = None,
    ) -> "JarvisService":
        if cls._instance is None:
            cls._instance = cls(
                db_manager=db_manager,
                personal_ai_controller=personal_ai_controller,
                central_router=central_router,
            )
        return cls._instance

    def _load_profiles_from_database(self) -> None:
        """Load and decrypt active speaker biometric profiles from SQLite database."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT user_id, encrypted_embedding_blob, encryption_salt
                    FROM voice_profiles
                    WHERE is_active = 1
                    """
                )
                for u_id, enc_blob, nonce_b64 in cursor.fetchall():
                    try:
                        meta, emb = self.biometrics.decrypt_profile(enc_blob, nonce_b64)
                        self.biometrics._enrolled_cache[u_id] = (meta, emb)
                    except Exception:
                        continue
            except Exception:
                pass

    def _load_proactive_settings_from_db(self, user_id: str) -> None:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT enabled, quiet_hours_enabled, quiet_hours_start, quiet_hours_end,
                           ram_threshold_pct, cpu_threshold_pct, disk_threshold_gb, battery_low_threshold_pct
                    FROM proactive_settings
                    WHERE user_id = ?
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
                if row:
                    cfg = self.proactive_engine.config
                    cfg.enabled = bool(row[0])
                    cfg.quiet_hours_enabled = bool(row[1])
                    cfg.quiet_hours_start = str(row[2])
                    cfg.quiet_hours_end = str(row[3])
                    cfg.ram_threshold_pct = float(row[4])
                    cfg.cpu_threshold_pct = float(row[5])
                    cfg.disk_threshold_gb = float(row[6])
                    cfg.battery_low_threshold_pct = float(row[7])
            except Exception:
                pass

    def persist_proactive_config(self, user_id: str = "USR-operator") -> None:
        cfg = self.proactive_engine.config
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO user_accounts (id, username, email, password_hash, salt, display_name, role, created_at, updated_at)
                VALUES (?, ?, ?, 'insecure_placeholder', 'salt', ?, 'USER', ?, ?)
                """,
                (user_id, f"user_{user_id}", f"{user_id}@local", user_id, now_iso, now_iso),
            )
            cursor.execute(
                """
                INSERT INTO proactive_settings (
                    user_id, enabled, quiet_hours_enabled, quiet_hours_start, quiet_hours_end,
                    ram_threshold_pct, cpu_threshold_pct, disk_threshold_gb, battery_low_threshold_pct, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    enabled = excluded.enabled,
                    quiet_hours_enabled = excluded.quiet_hours_enabled,
                    quiet_hours_start = excluded.quiet_hours_start,
                    quiet_hours_end = excluded.quiet_hours_end,
                    ram_threshold_pct = excluded.ram_threshold_pct,
                    cpu_threshold_pct = excluded.cpu_threshold_pct,
                    disk_threshold_gb = excluded.disk_threshold_gb,
                    battery_low_threshold_pct = excluded.battery_low_threshold_pct,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    1 if cfg.enabled else 0,
                    1 if cfg.quiet_hours_enabled else 0,
                    cfg.quiet_hours_start,
                    cfg.quiet_hours_end,
                    cfg.ram_threshold_pct,
                    cfg.cpu_threshold_pct,
                    cfg.disk_threshold_gb,
                    cfg.battery_low_threshold_pct,
                    now_iso,
                ),
            )

    def _persist_session_state(self, session_id: str, user_id: str, state: JarvisState) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    INSERT INTO voice_sessions (session_id, user_id, state, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state = excluded.state,
                        updated_at = excluded.updated_at
                    """,
                    (session_id, user_id, state.value, now_iso, now_iso),
                )
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # Assistant Lifecycle Controls
    # -------------------------------------------------------------------------

    def start_assistant(self, session_id: str = "default", user_id: str = "USR-operator", enable_wake_word: bool = True) -> Dict[str, Any]:
        """Start JARVIS assistant session and optional wake-word listener."""
        if self.pai_controller.emergency_ctrl.is_shutdown:
            raise RuntimeError("Cannot start JARVIS while Emergency Stop is active. Reset emergency stop first.")
        sess = self.conversation_engine.create_session(user_id=user_id, session_id=session_id)
        sess.state = JarvisState.LISTENING if enable_wake_word else JarvisState.ACTIVE
        self._assistant_running = True
        ww_status = self.wake_detector.start_listening() if enable_wake_word else {"is_listening": False}
        self._persist_session_state(session_id, user_id, sess.state)
        self._record_voice_audit(user_id, "ASSISTANT_STARTED", "SUCCESS", f"Session={session_id}, wake_word={enable_wake_word}")
        return {
            "running": True,
            "session_id": session_id,
            "state": sess.state.value,
            "wake_word": ww_status,
        }

    def stop_assistant(self, session_id: str = "default", user_id: str = "USR-operator") -> Dict[str, Any]:
        """Pause JARVIS listener and stop any active speech output cleanly."""
        self.tts.interrupt()
        ww_status = self.wake_detector.stop_listening()
        self._assistant_running = False
        sess = self.conversation_engine.get_or_create_session(user_id=user_id, session_id=session_id)
        sess.state = JarvisState.STANDBY
        self._persist_session_state(session_id, user_id, sess.state)
        self._record_voice_audit(user_id, "ASSISTANT_STOPPED", "SUCCESS", f"Session={session_id}")
        return {
            "running": False,
            "session_id": session_id,
            "state": sess.state.value,
            "wake_word": ww_status,
        }

    def trigger_emergency_stop(self, triggered_by: str = "operator", reason: str = "JARVIS Emergency Stop") -> Dict[str, Any]:
        """Immediately halt TTS, wake-word detection, and trip Personal AI emergency kill switch."""
        self.tts.interrupt()
        self.wake_detector.shutdown()
        self._assistant_running = False
        emerg = self.pai_controller.emergency_ctrl.trigger_emergency_shutdown(triggered_by=triggered_by, reason=reason)
        for sess in self.conversation_engine._sessions.values():
            sess.state = JarvisState.SHUTDOWN
        self._record_voice_audit(triggered_by, "EMERGENCY_STOP", "SHUTDOWN", reason)
        return {
            "state": JarvisState.SHUTDOWN.value,
            "emergency_active": emerg.is_active,
            "revoked_tickets_count": emerg.revoked_tickets_count,
            "triggered_at": emerg.triggered_at,
            "reason": emerg.reason,
        }

    def reset_emergency_stop(self, authorized_by: str = "operator") -> Dict[str, Any]:
        """Reset emergency stop and restore standby capability."""
        res = self.pai_controller.emergency_ctrl.reset_shutdown(authorized_by=authorized_by)
        self.wake_detector.enable()
        for sess in self.conversation_engine._sessions.values():
            sess.state = JarvisState.STANDBY
        self._record_voice_audit(authorized_by, "EMERGENCY_RESET", "SUCCESS", "Emergency stop cleared.")
        return {"state": JarvisState.STANDBY.value, "emergency_active": res.is_active}

    def get_assistant_status(self, user_id: str = "USR-operator", session_id: str = "default") -> Dict[str, Any]:
        """Return holistic real-time status of all JARVIS subsystems."""
        sess = self.conversation_engine.get_session(session_id)
        profile = self.get_voice_profile(user_id)
        return {
            "running": self._assistant_running,
            "session_id": session_id,
            "state": sess.state.value if sess else JarvisState.STANDBY.value,
            "speaker_verified": sess.speaker_verified if sess else False,
            "emergency_shutdown": self.pai_controller.emergency_ctrl.is_shutdown,
            "wake_word": self.wake_detector.get_status(),
            "stt_backend": self.stt.get_backend_status(),
            "tts_backend": self.tts.probe_audio_output_hardware(),
            "voice_profile_enrolled": bool(profile and profile.is_active),
            "pending_approvals_count": len(self.pai_controller.approval_mgr.list_pending_tickets()),
            "proactive": {
                "enabled": self.proactive_engine.config.enabled,
                "quiet_hours_active": self.proactive_engine.is_quiet_hours(),
                "enabled_categories": list(self.proactive_engine.config.enabled_categories),
            },
        }

    # -------------------------------------------------------------------------
    # Voice Biometrics Enrollment & Verification
    # -------------------------------------------------------------------------

    def add_enrollment_sample(self, user_id: str, audio_bytes: bytes) -> VoiceSampleQuality:
        waveform, meta = self.biometrics.audio_processor.read_audio_bytes(audio_bytes)
        quality = self.biometrics.validate_sample_quality(waveform, meta.sample_rate)
        if quality.is_acceptable:
            self._enrollment_buffers.setdefault(user_id, []).append(audio_bytes)
        return quality

    def get_enrollment_sample_count(self, user_id: str) -> int:
        return len(self._enrollment_buffers.get(user_id, []))

    def finalize_enrollment(
        self,
        user_id: str,
        profile_name: str = "Primary Voice",
        verification_threshold: float = 0.75,
        anti_spoofing: bool = True,
    ) -> VoiceProfileData:
        samples = self._enrollment_buffers.get(user_id, [])
        if len(samples) < 3:
            raise ValueError(f"At least 3 valid samples required for enrollment, got {len(samples)}")
        profile = self.enroll_voice_profile(
            user_id=user_id,
            profile_name=profile_name,
            audio_samples=samples,
            verification_threshold=verification_threshold,
            anti_spoofing_enabled=anti_spoofing,
        )
        self._enrollment_buffers.pop(user_id, None)
        return profile

    def enroll_voice_profile(
        self,
        user_id: str,
        profile_name: str,
        audio_samples: List[bytes],
        verification_threshold: float = 0.75,
        anti_spoofing_enabled: bool = True,
    ) -> VoiceProfileData:
        profile_data, ciphertext, nonce_b64 = self.biometrics.enroll_speaker(
            user_id=user_id,
            profile_name=profile_name,
            audio_samples=audio_samples,
            verification_threshold=verification_threshold,
            anti_spoofing_enabled=anti_spoofing_enabled,
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO user_accounts (id, username, email, password_hash, salt, display_name, role, created_at, updated_at)
                VALUES (?, ?, ?, 'insecure_placeholder', 'salt', ?, 'USER', ?, ?)
                """,
                (user_id, f"user_{user_id}", f"{user_id}@local", user_id, now_iso, now_iso),
            )
            cursor.execute("UPDATE voice_profiles SET is_active = 0 WHERE user_id = ?", (user_id,))
            cursor.execute(
                """
                INSERT INTO voice_profiles (
                    id, user_id, profile_name, is_active, sample_count,
                    f0_mean_hz, f0_std_hz, spectral_centroid_hz,
                    encrypted_embedding_blob, encryption_salt,
                    verification_threshold, anti_spoofing_enabled,
                    enrolled_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    is_active = 1,
                    verification_threshold = excluded.verification_threshold,
                    anti_spoofing_enabled = excluded.anti_spoofing_enabled,
                    encrypted_embedding_blob = excluded.encrypted_embedding_blob,
                    encryption_salt = excluded.encryption_salt,
                    updated_at = excluded.updated_at
                """,
                (
                    profile_data.profile_id,
                    user_id,
                    profile_name,
                    1,
                    profile_data.sample_count,
                    profile_data.f0_mean_hz,
                    profile_data.f0_std_hz,
                    profile_data.spectral_centroid_hz,
                    ciphertext,
                    nonce_b64,
                    profile_data.verification_threshold,
                    1 if profile_data.anti_spoofing_enabled else 0,
                    profile_data.enrolled_at,
                    now_iso,
                ),
            )
        self._record_voice_audit(
            user_id,
            "VOICE_ENROLLMENT",
            "SUCCESS",
            f"Enrolled '{profile_name}' ({len(audio_samples)} samples, thresh={profile_data.verification_threshold:.2f}).",
        )
        return profile_data

    def verify_voice(
        self,
        user_id: str,
        audio_bytes: bytes,
        sample_rate: int = 16000,
    ) -> SpeakerVerificationVerdict:
        verdict = self.biometrics.verify_speaker_turn(user_id, audio_bytes, sample_rate=sample_rate)
        self._record_voice_audit(
            user_id,
            "SPEAKER_VERIFICATION",
            verdict.outcome.value,
            f"Similarity: {verdict.similarity_score:.2f}, Liveness: {verdict.liveness_score:.2f}",
        )
        return verdict

    verify_speaker_voice = verify_voice

    def get_voice_profile(self, user_id: str) -> Optional[VoiceProfileData]:
        cached = self.biometrics._enrolled_cache.get(user_id)
        if cached:
            return cached[0]

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT id, user_id, profile_name, sample_count, f0_mean_hz, f0_std_hz,
                           spectral_centroid_hz, verification_threshold, anti_spoofing_enabled,
                           enrolled_at, is_active
                    FROM voice_profiles
                    WHERE user_id = ? AND is_active = 1
                    ORDER BY enrolled_at DESC LIMIT 1
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
                if row:
                    return VoiceProfileData(
                        profile_id=row[0],
                        user_id=row[1],
                        profile_name=row[2],
                        sample_count=row[3],
                        f0_mean_hz=row[4],
                        f0_std_hz=row[5],
                        spectral_centroid_hz=row[6],
                        embedding_dim=32,
                        verification_threshold=row[7],
                        anti_spoofing_enabled=bool(row[8]),
                        enrolled_at=row[9],
                        is_active=bool(row[10]),
                    )
            except Exception:
                pass
        return None

    def revoke_voice_profile(self, user_id: str) -> bool:
        self.biometrics.revoke_profile(user_id)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("UPDATE voice_profiles SET is_active = 0 WHERE user_id = ?", (user_id,))
            except Exception:
                return False
        self._record_voice_audit(user_id, "VOICE_REVOCATION", "SUCCESS", "Voice biometric profile deactivated.")
        return True

    # -------------------------------------------------------------------------
    # Conversation, History & Tool Bridge
    # -------------------------------------------------------------------------

    def process_voice_turn(
        self,
        user_id: str,
        audio_bytes: bytes,
        session_id: Optional[str] = None,
        transcript_hint: Optional[str] = None,
        skip_wake_word_check: bool = False,
        voice_id: str = "founders_calm",
    ) -> Dict[str, Any]:
        res = self.conversation_engine.process_voice_turn(
            user_id=user_id,
            audio_bytes=audio_bytes,
            session_id=session_id,
            transcript_hint=transcript_hint,
            skip_wake_word_check=skip_wake_word_check,
            voice_id=voice_id,
        )
        sid = res.get("session_id", session_id or "default")
        self._persist_session_state(sid, user_id, JarvisState(res.get("state", "STANDBY")))
        return res

    def process_text_turn(
        self,
        user_id: str,
        query: str,
        session_id: Optional[str] = None,
        voice_id: str = "founders_calm",
        verbosity: Optional[str] = None,
        speed: Optional[float] = None,
    ) -> Dict[str, Any]:
        res = self.conversation_engine.process_text_turn(
            user_id=user_id,
            query=query,
            session_id=session_id,
            voice_id=voice_id,
            verbosity=verbosity,
            speed=speed,
        )
        sid = res.get("session_id", session_id or "default")
        self._persist_session_state(sid, user_id, JarvisState(res.get("state", "STANDBY")))
        return res

    def interrupt(self, session_id: str) -> JarvisState:
        st = self.conversation_engine.handle_barge_in_interrupt(session_id)
        self._record_voice_audit("USR-operator", "BARGE_IN_INTERRUPT", st.value, f"Session={session_id}")
        return st

    def list_tools(self) -> List[Dict[str, Any]]:
        return self.tool_bridge.registry.list_tools()

    def execute_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        user_id: str = "USR-operator",
        session_id: Optional[str] = None,
        ticket_id: Optional[str] = None,
        confirmed: bool = False,
    ) -> ToolExecutionResult:
        res = self.tool_bridge.registry.execute_tool(
            tool_name=tool_name,
            arguments=arguments,
            user_id=user_id,
            session_id=session_id,
            ticket_id=ticket_id,
            confirmed=confirmed,
        )
        self._record_voice_audit(
            user_id,
            f"TOOL:{tool_name}",
            res.status,
            f"risk={res.risk_tier}, ticket={res.ticket_id or 'none'}",
        )
        return res

    def get_conversation_history(self, session_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        turns: List[Dict[str, Any]] = []
        if session_id:
            sess = self.conversation_engine.get_session(session_id)
            if sess:
                turns = [asdict(t) for t in sess.history[-limit:]]
        else:
            for sess in self.conversation_engine._sessions.values():
                for t in sess.history:
                    d = asdict(t)
                    d["session_id"] = sess.session_id
                    turns.append(d)
            turns = sorted(turns, key=lambda x: x["timestamp"])[-limit:]
        return turns

    def clear_conversation_history(self, session_id: Optional[str] = None) -> int:
        cleared = 0
        if session_id:
            sess = self.conversation_engine.get_session(session_id)
            if sess:
                cleared = len(sess.history)
                sess.history.clear()
        else:
            for sess in self.conversation_engine._sessions.values():
                cleared += len(sess.history)
                sess.history.clear()
        self._record_voice_audit("USR-operator", "HISTORY_CLEARED", "SUCCESS", f"Cleared {cleared} turns")
        return cleared

    def get_activity_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT id, user_id, event_type, outcome, details, timestamp
                    FROM voice_audit_log
                    ORDER BY timestamp DESC
                    LIMIT ?
                    """,
                    (limit,),
                )
                for row in cursor.fetchall():
                    entries.append({
                        "id": row[0],
                        "user_id": row[1],
                        "event_type": row[2],
                        "outcome": row[3],
                        "details": row[4],
                        "timestamp": row[5],
                    })
            except Exception:
                pass
        return entries

    def _record_voice_audit(self, user_id: str, event_type: str, outcome: str, details: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    INSERT INTO voice_audit_log (id, user_id, event_type, outcome, details, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"vaud_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}",
                        user_id,
                        event_type,
                        outcome,
                        details,
                        now_iso,
                    ),
                )
            except Exception:
                pass

    def get_proactive_alerts(self) -> List[ProactiveAlert]:
        health = {
            "emergency_shutdown_inactive": not self.pai_controller.emergency_ctrl.is_shutdown,
            "voice_biometrics_ready": len(self.biometrics._master_key) == 32,
        }
        return self.proactive_engine.inspect_vitals_and_generate_alerts(service_health=health)
