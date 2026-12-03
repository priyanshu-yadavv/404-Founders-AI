"""
404 FOUNDERS — Real-Time JARVIS Conversation Engine
Orchestrates the full voice-and-text conversational pipeline:
Input -> State Validation -> Wake Word -> Speaker Verification -> STT -> Memory Context
-> Tool Bridge OR CentralIntelligenceRouter -> Adaptive Bilingual Response -> TTS -> Memory Log.

Supports English, Hindi, and Hinglish, multi-turn follow-ups, adaptive verbosity,
uncertainty signaling, error recovery, and barge-in interrupts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional
import uuid

from core.intelligence.central_router import CentralIntelligenceRouter
from jarvis.models import (
    ConversationTurn,
    JarvisState,
    SpeakerVerificationOutcome,
    SpeakerVerificationVerdict,
    WakeWordResult,
    is_valid_state_transition,
)
from jarvis.speech_recognition import JarvisSTTEngine, JarvisTranscriptionResult
from jarvis.speech_synthesis import JarvisSpeechOutput, JarvisTTSEngine
from jarvis.tool_bridge import JarvisToolBridge, ToolExecutionResult
from jarvis.voice_biometrics import VoiceBiometricsEngine
from jarvis.wake_word import WakeWordDetector
from memory.short_term.short_term_memory import ShortTermMemory
from personal_ai.router import PersonalAIIntent


@dataclass
class ConversationSession:
    """Active conversational session state and episodic turn memory."""
    session_id: str
    user_id: str
    state: JarvisState = JarvisState.STANDBY
    is_authenticated: bool = False
    language_preference: str = "auto"
    verbosity_mode: str = "balanced"  # "concise" | "balanced" | "detailed"
    history: List[ConversationTurn] = field(default_factory=list)
    last_interaction_time: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    active_topic: Optional[str] = None
    last_tool_payload: Optional[Dict[str, Any]] = None

    @property
    def speaker_verified(self) -> bool:
        return self.is_authenticated

    @property
    def created_at(self) -> str:
        return self.last_interaction_time

    @property
    def turns(self) -> List[ConversationTurn]:
        return self.history


class JarvisConversationEngine:
    """
    Central JARVIS Conversational Assistant Engine.
    Integrates CentralIntelligenceRouter (12 engines), PersonalAI tool bridge,
    ShortTermMemory, speaker verification, STT, and TTS.
    """

    MAX_HISTORY_TURNS = 20

    # Queries matching intelligence/math/code/reasoning rather than host OS tools
    COGNITIVE_QUERY_HINTS = {
        "calculate", "solve", "equation", "derivative", "integral", "matrix",
        "math", "theorem", "deduce", "syllogism", "fallacy", "brainstorm",
        "summarize", "define", "what is", "explain", "analyze python", "complexity",
        "plan ", "subtasks", "evaluate output", "kya hai", "samjhao", "batao kya",
    }

    def __init__(
        self,
        wake_detector: Optional[WakeWordDetector] = None,
        biometrics_engine: Optional[VoiceBiometricsEngine] = None,
        stt_engine: Optional[JarvisSTTEngine] = None,
        tts_engine: Optional[JarvisTTSEngine] = None,
        tool_bridge: Optional[JarvisToolBridge] = None,
        central_router: Optional[CentralIntelligenceRouter] = None,
        short_term_memory: Optional[ShortTermMemory] = None,
        autonomous_orchestrator: Optional[Any] = None,
    ) -> None:
        self.wake_detector = wake_detector or WakeWordDetector()
        self.biometrics = biometrics_engine or VoiceBiometricsEngine()
        self.stt = stt_engine or JarvisSTTEngine()
        self.tts = tts_engine or JarvisTTSEngine()
        self.tools = tool_bridge or JarvisToolBridge()
        self.central_router = central_router or CentralIntelligenceRouter()
        self.short_term_memory = short_term_memory
        self.autonomous_orchestrator = autonomous_orchestrator
        self._sessions: Dict[str, ConversationSession] = {}

    def get_or_create_session(self, user_id: str, session_id: Optional[str] = None) -> ConversationSession:
        s_id = session_id or f"jsess_{uuid.uuid4().hex[:12]}"
        if s_id not in self._sessions:
            self._sessions[s_id] = ConversationSession(
                session_id=s_id,
                user_id=user_id,
                state=JarvisState.STANDBY,
                is_authenticated=False,
            )
        return self._sessions[s_id]

    def create_session(
        self,
        user_id: str,
        language_hint: str = "en",
        session_id: Optional[str] = None,
        verbosity_mode: str = "balanced",
    ) -> ConversationSession:
        sess = self.get_or_create_session(user_id=user_id, session_id=session_id)
        sess.language_preference = language_hint
        sess.verbosity_mode = verbosity_mode
        return sess

    def get_session(self, session_id: str) -> Optional[ConversationSession]:
        return self._sessions.get(session_id)

    def transition_state(self, session_id: str, target_state: JarvisState) -> JarvisState:
        """Transition session state cleanly, rejecting invalid transitions safely."""
        sess = self._sessions.get(session_id)
        if not sess:
            return JarvisState.STANDBY
        if not is_valid_state_transition(sess.state, target_state):
            raise ValueError(f"Invalid JARVIS state transition: {sess.state.value} -> {target_state.value}")
        sess.state = target_state
        return sess.state

    def update_state(self, session_id: str, state: JarvisState) -> None:
        sess = self._sessions.get(session_id)
        if sess:
            sess.state = state

    def handle_barge_in_interrupt(self, session_id: str) -> JarvisState:
        """Handle immediate user barge-in / speech interrupt."""
        self.tts.interrupt()
        session = self.get_or_create_session("USR-operator", session_id=session_id)
        session.state = JarvisState.INTERRUPTED
        return session.state

    def process_voice_turn(
        self,
        user_id: str,
        audio_bytes: bytes,
        session_id: Optional[str] = None,
        transcript_hint: Optional[str] = None,
        skip_wake_word_check: bool = False,
        voice_id: str = "founders_calm",
    ) -> Dict[str, Any]:
        """Execute end-to-end voice turn: wake-word -> biometrics -> STT -> engine/tools -> TTS."""
        session = self.get_or_create_session(user_id, session_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        session.last_interaction_time = now_iso

        if session.state == JarvisState.SHUTDOWN:
            msg = "JARVIS assistant is currently in SHUTDOWN state. Start the assistant to resume."
            return self._build_error_payload(session, msg, "SHUTDOWN", now_iso)

        # 1. Wake-word gate
        if not skip_wake_word_check and session.state in (JarvisState.STANDBY, JarvisState.IDLE):
            wake_result: WakeWordResult = self.wake_detector.detect(
                audio_bytes=audio_bytes if audio_bytes else None,
                transcript_hint=transcript_hint,
            )
            if not wake_result.detected:
                standby_msg = "Standing by. Speak 'Hey Founders' to activate."
                return {
                    "session_id": session.session_id,
                    "state": session.state.value,
                    "is_authenticated": False,
                    "wake_word_detected": False,
                    "transcript": transcript_hint or "",
                    "detected_language": "en",
                    "language": "en",
                    "assistant_response": standby_msg,
                    "assistant_reply": standby_msg,
                    "message": standby_msg,
                    "audio_base64": None,
                    "audio_base64_uri": None,
                    "requires_ticket": False,
                    "timestamp": now_iso,
                }
            session.state = JarvisState.WAKE_WORD_DETECTED

        # 2. Biometric speaker verification gate
        session.state = JarvisState.VERIFYING_VOICE
        verdict: SpeakerVerificationVerdict = self.biometrics.verify_speaker_turn(user_id, audio_bytes)

        if verdict.outcome != SpeakerVerificationOutcome.VERIFIED:
            session.state = JarvisState.ACCESS_DENIED
            session.is_authenticated = False

            if verdict.outcome == SpeakerVerificationOutcome.ENROLLMENT_REQUIRED:
                reply = "Voice authentication requires initial voice profile enrollment. Please complete enrollment first."
            elif verdict.outcome == SpeakerVerificationOutcome.SPOOF_SUSPECTED:
                reply = "Voice authentication rejected: acoustic liveness check failed (possible recording or synthetic audio)."
            else:
                reply = "Voice verification could not confirm your identity. Access to personal AI tools is restricted."

            tts_out = self.tts.synthesize_response(reply, language="en", voice_id=voice_id)
            return {
                "session_id": session.session_id,
                "state": session.state.value,
                "is_authenticated": False,
                "verification": {
                    "outcome": verdict.outcome.value,
                    "similarity": verdict.similarity_score,
                    "liveness": verdict.liveness_score,
                    "reason": verdict.reason,
                },
                "transcript": transcript_hint or "",
                "detected_language": "en",
                "language": "en",
                "assistant_response": reply,
                "assistant_reply": reply,
                "audio_base64": tts_out.audio_base64,
                "audio_base64_uri": tts_out.audio_base64_uri,
                "requires_ticket": False,
                "timestamp": now_iso,
            }

        session.is_authenticated = True
        session.state = JarvisState.LISTENING

        # 3. Speech recognition (STT)
        transcription: JarvisTranscriptionResult = self.stt.transcribe_audio_bytes(
            audio_bytes,
            context_transcription_hint=transcript_hint,
        )
        user_query = transcription.text.strip()
        detected_lang = transcription.detected_language

        if not user_query or transcription.is_silence:
            session.state = JarvisState.STANDBY
            msg = "Voice verified, but no clear spoken command was detected."
            return {
                "session_id": session.session_id,
                "state": session.state.value,
                "is_authenticated": True,
                "transcript": "",
                "detected_language": detected_lang,
                "language": detected_lang,
                "assistant_response": msg,
                "assistant_reply": msg,
                "message": msg,
                "audio_base64": None,
                "timestamp": now_iso,
            }

        session.state = JarvisState.PROCESSING
        return self._execute_conversational_step(
            session,
            user_query,
            detected_lang,
            voice_id=voice_id,
        )

    def process_text_turn(
        self,
        user_id: str,
        query: str,
        session_id: Optional[str] = None,
        voice_id: str = "founders_calm",
        verbosity: Optional[str] = None,
        speed: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Process conversational turn from verified text or browser-transcribed query."""
        session = self.get_or_create_session(user_id, session_id)
        if session.state == JarvisState.SHUTDOWN:
            return self._build_error_payload(
                session,
                "JARVIS assistant is currently shut down. Start the assistant to continue.",
                "SHUTDOWN",
                datetime.now(timezone.utc).isoformat(),
            )
        if verbosity:
            session.verbosity_mode = verbosity
        session.is_authenticated = True
        session.state = JarvisState.PROCESSING
        lang = self.stt.identify_language(query)
        return self._execute_conversational_step(
            session,
            query,
            lang,
            voice_id=voice_id,
            speed=speed,
        )

    def _should_route_to_autonomous_orchestrator(self, query: str) -> bool:
        """Detect complex multi-step objectives best handled by Phase 14 Multi-Agent Orchestrator."""
        q = query.lower()
        # Explicit multi-step triggers (English, Hindi, Hinglish)
        triggers = (
            "mera project check karo",
            "project check karo",
            "kya improve karna",
            "prepare a complete",
            "technical report",
            "analyze my cybersecurity project",
            "autonomous task",
            "multi-agent",
            "orchestrate",
            "check my project and",
            "audit the project",
        )
        return any(t in q for t in triggers)

    def _run_autonomous_task_for_jarvis(self, session: ConversationSession, objective: str, language: str) -> Dict[str, Any]:
        """Decompose, execute, and verify complex objective via Phase 14 AutonomousOrchestrator."""
        orch = self.autonomous_orchestrator
        task = orch.create_task(
            objective=objective,
            user_id=session.user_id,
            session_id=session.session_id,
            auto_execute=True,
        )
        t_dict = task.to_dict()
        agents_list = ", ".join(sorted({s.assigned_agent for s in task.plan.subtasks}))
        report = task.final_report or {}
        highlights = report.get("highlights") or []
        recs = report.get("recommendations") or []
        ver = report.get("verified_by_review_agent", False)

        if task.status == "WAITING_FOR_APPROVAL":
            pending = orch.permissions.list_pending_approvals(task_id=task.task_id)
            p_desc = pending[0]["action_summary"] if pending else "sensitive action"
            reply_en = (
                f"Objective understood: '{objective}'. Created plan {task.plan.plan_id} with agents [{agents_list}]. "
                f"Execution paused cleanly for operator approval on: {p_desc} (task {task.task_id})."
            )
            reply_hi = (
                f"Objective samajh liya: '{objective}'. Agents [{agents_list}] ke saath plan banaya gaya (task {task.task_id}). "
                f"Yeh action approval maang raha hai: {p_desc}. Kripya approve karein."
            )
        else:
            top_hi = " | ".join(highlights[:3])
            top_rec = "; ".join(recs[:3]) if recs else "No urgent critical issues flagged in scanned modules."
            reply_en = (
                f"Objective understood: '{objective}'. Orchestrated task {task.task_id} across agents [{agents_list}]. "
                f"Status: {task.status} (Review verified={ver}). "
                f"Findings: {top_hi}. Recommendations: {top_rec}"
            )
            reply_hi = (
                f"Maine aapka request samjha: '{objective}'. Task {task.task_id} agents [{agents_list}] ke through {task.status} hua "
                f"(Verification={'PASS' if ver else 'FLAGGED'}). Findings: {top_hi}. Recommendations: {top_rec}"
            )

        return {
            "task_id": task.task_id,
            "status": task.status,
            "agents_involved": sorted({s.assigned_agent for s in task.plan.subtasks}),
            "plan": task.plan.to_dict(),
            "final_report": report,
            "reply": reply_hi if language in ("hi", "hinglish") else reply_en,
            "requires_approval": task.status == "WAITING_FOR_APPROVAL",
        }

    def _should_route_to_personal_ai(self, query: str) -> bool:
        """Distinguish host computer actions/telemetry vs cognitive/general intelligence queries."""
        routing = self.tools.controller.router.route_user_query(query)
        if routing.intent != PersonalAIIntent.GENERAL_ASSISTANCE:
            # Check if specifically math / pure coding analysis snippet
            q_low = query.lower()
            if any(h in q_low for h in ("calculate ", "solve ", "derivative", "integral", "matrix", "fallacy", "syllogism", "brainstorm")):
                return False
            return True
        return False

    def _execute_conversational_step(
        self,
        session: ConversationSession,
        user_query: str,
        language: str,
        voice_id: str = "founders_calm",
        speed: Optional[float] = None,
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_q = self._strip_wake_words(user_query)
        resolved_query = self._resolve_follow_up(clean_q, session)

        # Record incoming user turn in ShortTermMemory if wired
        if self.short_term_memory is not None:
            try:
                self.short_term_memory.add_turn(
                    user_id=session.user_id,
                    session_id=session.session_id,
                    sender="user",
                    content=user_query,
                )
            except Exception:
                pass

        is_uncertain = False
        engines_used: List[str] = []
        tool_called: Optional[str] = None
        tool_status = "SUCCESS"
        tool_result_payload: Dict[str, Any] = {}
        requires_approval = False
        risk_tier = "READ_ONLY"
        ticket_id: Optional[str] = None
        intent_val = "GENERAL_CONVERSATION"

        try:
            if self.autonomous_orchestrator is not None and self._should_route_to_autonomous_orchestrator(resolved_query):
                auto_res = self._run_autonomous_task_for_jarvis(session, resolved_query, language)
                tool_called = f"autonomous_orchestrator.{auto_res['task_id']}"
                tool_status = auto_res["status"]
                tool_result_payload = auto_res
                requires_approval = bool(auto_res.get("requires_approval", False))
                risk_tier = "MULTI_AGENT_ORCHESTRATION"
                intent_val = "AUTONOMOUS_TASK"
                engines_used = auto_res["agents_involved"]
                session.last_tool_payload = auto_res
                session.active_topic = "AUTONOMOUS_TASK"
                response_text = auto_res["reply"]
            elif self._should_route_to_personal_ai(resolved_query):
                tool_res: ToolExecutionResult = self.tools.map_and_execute_tool(
                    user_id=session.user_id,
                    query=resolved_query,
                    session_id=session.session_id,
                )
                tool_called = tool_res.tool_name
                tool_status = tool_res.status
                tool_result_payload = tool_res.raw_payload
                requires_approval = tool_res.requires_approval
                risk_tier = tool_res.risk_tier
                ticket_id = tool_res.ticket_id
                intent_val = tool_res.intent.value
                engines_used = ["personal_ai_tool_bridge"]

                session.last_tool_payload = tool_res.raw_payload
                session.active_topic = tool_res.intent.value
                response_text = (
                    tool_res.conversational_explanation_hi
                    if language in ("hi", "hinglish")
                    else tool_res.conversational_explanation_en
                )
            else:
                # Dispatch to CentralIntelligenceRouter (12 modules)
                c_res = self.central_router.dispatch(
                    query=resolved_query,
                    context_hints={"history_len": len(session.history), "language": language},
                )
                engines_used = [c_res.dispatch_plan.primary_engine] + list(c_res.dispatch_plan.secondary_engines)
                tool_called = f"intelligence.{c_res.dispatch_plan.primary_engine}"
                tool_result_payload = {
                    "primary_engine": c_res.dispatch_plan.primary_engine,
                    "confidence": c_res.dispatch_plan.intent_confidence,
                    "conflicts": c_res.conflicts_detected,
                }
                session.active_topic = c_res.dispatch_plan.primary_engine

                raw_summary = (c_res.combined_summary or "").strip()
                if c_res.dispatch_plan.intent_confidence < 0.45 or not raw_summary:
                    is_uncertain = True

                response_text = self._format_cognitive_reply(
                    raw_summary=raw_summary,
                    query=resolved_query,
                    language=language,
                    verbosity=session.verbosity_mode,
                    is_uncertain=is_uncertain,
                    primary_engine=c_res.dispatch_plan.primary_engine,
                )

        except Exception as e:
            session.state = JarvisState.ERROR
            is_uncertain = True
            tool_status = "ERROR"
            response_text = (
                f"Service recovery notice: unable to complete the request cleanly ({e}). Please check subsystem status or rephrase."
                if language == "en"
                else f"Request process karne mein error aaya ({e}). Kripya subsystem status check karein."
            )

        # Adaptive verbosity trimming when concise requested
        if session.verbosity_mode == "concise" and len(response_text) > 220:
            response_text = response_text.split("\n")[0][:217].rstrip() + "..."

        # Synthesize audio safely (graceful fallback if TTS fails)
        session.state = JarvisState.SPEAKING
        effective_voice = "founders_hindi" if language == "hi" else voice_id
        try:
            tts_out: Optional[JarvisSpeechOutput] = self.tts.synthesize_response(
                text=response_text,
                language="hi" if language == "hi" else "en",
                voice_id=effective_voice,
                speed=speed,
            )
            audio_b64 = tts_out.audio_base64
            audio_uri = tts_out.audio_base64_uri
            audio_dur = tts_out.duration_seconds
            used_voice_id = tts_out.voice_id
        except Exception:
            audio_b64 = ""
            audio_uri = ""
            audio_dur = 0.0
            used_voice_id = effective_voice

        turn = ConversationTurn(
            turn_id=f"turn_{uuid.uuid4().hex[:8]}",
            user_query=user_query,
            assistant_response=response_text,
            language=language,
            tool_called=tool_called,
            tool_result_summary=tool_status,
            requires_approval=requires_approval,
            ticket_id=ticket_id,
            timestamp=now_iso,
            audio_base64_uri=audio_uri,
            is_uncertain=is_uncertain,
            engines_used=engines_used,
        )

        session.history.append(turn)
        if len(session.history) > self.MAX_HISTORY_TURNS:
            session.history.pop(0)

        if self.short_term_memory is not None:
            try:
                self.short_term_memory.add_turn(
                    user_id=session.user_id,
                    session_id=session.session_id,
                    sender="assistant",
                    content=response_text,
                )
            except Exception:
                pass

        session.state = JarvisState.STANDBY

        return {
            "session_id": session.session_id,
            "turn_id": turn.turn_id,
            "state": session.state.value,
            "is_authenticated": session.is_authenticated,
            "user_query": user_query,
            "detected_language": language,
            "language": language,
            "assistant_response": response_text,
            "assistant_reply": response_text,
            "transcript": user_query,
            "tool_called": tool_called,
            "tool_status": tool_status,
            "tool_result": tool_result_payload,
            "requires_ticket": requires_approval,
            "required_permission": risk_tier,
            "ticket_request_id": ticket_id,
            "is_uncertain": is_uncertain,
            "engines_used": engines_used,
            "audio_base64": audio_b64,
            "audio_base64_uri": audio_uri,
            "tool_execution": {
                "tool_name": tool_called,
                "intent": intent_val,
                "risk_tier": risk_tier,
                "requires_approval": requires_approval,
                "ticket_id": ticket_id,
                "success": tool_status in ("SUCCESS", "APPROVAL_REQUIRED"),
            },
            "audio": {
                "base64_uri": audio_uri,
                "duration_seconds": audio_dur,
                "voice_id": used_voice_id,
            },
            "timestamp": now_iso,
        }

    def _format_cognitive_reply(
        self,
        raw_summary: str,
        query: str,
        language: str,
        verbosity: str,
        is_uncertain: bool,
        primary_engine: str,
    ) -> str:
        """Build natural grounded reply from CentralIntelligenceRouter output without hallucination."""
        q_low = query.lower().strip()
        if any(g in q_low for g in ("namaste", "hello", "hi jarvis", "hey founders", "kaise ho")) and len(q_low.split()) <= 4:
            if language in ("hi", "hinglish"):
                return "Namaste. Main 404 FOUNDERS JARVIS hoon — local telemetry, security audit, code analysis, aur system control mein aapki madad ke liye tayyar."
            return "Hello. 404 FOUNDERS JARVIS online and ready. I can inspect your machine, audit security, analyze repository code, or route modular reasoning tasks."

        # Extract core clean line(s) from combined router summary
        lines = [ln.strip() for ln in raw_summary.splitlines() if ln.strip() and not ln.strip().startswith("[Routing Plan]")]
        core_answer = " ".join(lines[:3]) if lines else raw_summary

        if is_uncertain:
            disclaimer_en = (
                "Note: 404 FOUNDERS local NeuralCore uses unweighted baseline parameters, and this query did not match "
                "a deterministic tool or verified high-confidence module. "
            )
            disclaimer_hi = (
                "Notice: Local foundation LLM abhi pretrained nahi hai, aur is sawal par deterministic certainty kam hai. "
            )
            prefix = disclaimer_hi if language in ("hi", "hinglish") else disclaimer_en
            return prefix + (core_answer or f"Routed heuristically via {primary_engine}.")

        if verbosity == "detailed":
            return core_answer
        return core_answer[:480] if len(core_answer) > 480 else core_answer

    def _build_error_payload(self, session: ConversationSession, msg: str, status_str: str, now_iso: str) -> Dict[str, Any]:
        return {
            "session_id": session.session_id,
            "state": session.state.value,
            "is_authenticated": session.is_authenticated,
            "transcript": "",
            "detected_language": "en",
            "language": "en",
            "assistant_response": msg,
            "assistant_reply": msg,
            "tool_called": None,
            "tool_status": status_str,
            "tool_result": {"error": msg},
            "requires_ticket": False,
            "audio_base64": None,
            "timestamp": now_iso,
        }

    def _strip_wake_words(self, query: str) -> str:
        q = query.strip()
        for ww in self.wake_detector.wake_words:
            pattern = r"^(?:hey\s+|hi\s+|namaste\s+)?" + re.escape(ww) + r"[,:\s]*"
            q = re.sub(pattern, "", q, flags=re.IGNORECASE).strip()
        return q if q else query.strip()

    def _resolve_follow_up(self, query: str, session: ConversationSession) -> str:
        """Resolve conversational anaphora and follow-up references across turns."""
        q_lower = query.lower()
        if not session.history:
            return query

        if any(w in q_lower for w in ["inme se", "which of these", "tell me more", "aur batao", "explain this", "more details", "what about memory", "iski memory"]):
            if session.active_topic in ("DIAGNOSE_SYSTEM_PERFORMANCE", "MONITOR_PROCESSES"):
                return "show top running processes and memory usage"
            if session.active_topic == "INSPECT_HARDWARE":
                return "diagnose system performance CPU RAM hardware"
            if session.active_topic == "AUDIT_SECURITY":
                return "audit listening ports security posture"
            if session.active_topic == "ANALYZE_PROJECT_CODE":
                return "analyze repository git status and files"
        return query
