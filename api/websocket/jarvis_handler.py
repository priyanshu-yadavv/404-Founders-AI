"""
404 FOUNDERS — Real-Time WebSocket Handler for JARVIS Assistant
Provides bi-directional streaming for assistant lifecycle control, wake-word events,
speaker verification, live transcription, tool-augmented conversational processing,
approval requests, barge-in interrupts, proactive alerts, and emergency stop.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import time
from typing import Any, Dict, Optional

from fastapi import WebSocket, WebSocketDisconnect
from jarvis.models import JarvisState
from jarvis.service import JarvisService


async def handle_jarvis_websocket_session(
    websocket: WebSocket,
    services: Dict[str, Any],
) -> None:
    """
    Handle real-time WebSocket session for JARVIS voice assistant.
    Endpoint: /ws/v1/jarvis
    """
    # Optional Bearer / query token validation: reject explicitly invalid tokens
    auth_mgr = services.get("auth_manager")
    query_token = websocket.query_params.get("token")
    auth_header = websocket.headers.get("authorization")
    token = query_token
    if not token and auth_header:
        parts = auth_header.strip().split()
        token = parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else parts[0]

    user_id = "USR-operator"
    if token and auth_mgr is not None:
        user_obj = auth_mgr.validate_session(token)
        if user_obj is None:
            await websocket.close(code=1008, reason="Invalid or expired session token")
            return
        user_id = user_obj.id

    await websocket.accept()

    jarvis_svc: Optional[JarvisService] = services.get("jarvis_service")
    if jarvis_svc is None:
        jarvis_svc = JarvisService.get_instance(
            db_manager=services.get("db_manager"),
            personal_ai_controller=services.get("personal_ai_controller"),
            central_router=services.get("central_router"),
        )
        services["jarvis_service"] = jarvis_svc

    session_id = f"jarvis_ws_{int(time.time() * 1000)}"
    sess = jarvis_svc.conversation_engine.create_session(user_id=user_id, session_id=session_id)
    current_state = sess.state

    await websocket.send_text(
        json.dumps({
            "type": "connected",
            "session_id": session_id,
            "user_id": user_id,
            "state": current_state.value,
            "assistant_status": jarvis_svc.get_assistant_status(user_id=user_id, session_id=session_id),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
    )

    try:
        while True:
            raw_msg = await websocket.receive_text()
            try:
                data = json.loads(raw_msg)
            except Exception:
                await websocket.send_text(json.dumps({"type": "error", "message": "Malformed JSON payload"}))
                continue

            msg_type = data.get("type", "interact")

            if msg_type == "ping":
                await websocket.send_text(json.dumps({"type": "pong", "timestamp": time.time()}))

            elif msg_type == "init":
                user_id = data.get("user_id", user_id)
                session_id = data.get("session_id", session_id)
                sess = jarvis_svc.conversation_engine.create_session(user_id=user_id, session_id=session_id)
                await websocket.send_text(json.dumps({
                    "type": "initialized",
                    "session_id": session_id,
                    "user_id": user_id,
                    "state": sess.state.value,
                }))

            elif msg_type == "start":
                try:
                    st = jarvis_svc.start_assistant(
                        session_id=session_id,
                        user_id=user_id,
                        enable_wake_word=bool(data.get("enable_wake_word", True)),
                    )
                    current_state = JarvisState(st["state"])
                    await websocket.send_text(json.dumps({
                        "type": "state_changed",
                        "state": current_state.value,
                        "running": st["running"],
                        "wake_word": st["wake_word"],
                    }))
                except Exception as exc:
                    await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))

            elif msg_type == "stop":
                st = jarvis_svc.stop_assistant(session_id=session_id, user_id=user_id)
                current_state = JarvisState(st["state"])
                await websocket.send_text(json.dumps({
                    "type": "state_changed",
                    "state": current_state.value,
                    "running": st["running"],
                }))

            elif msg_type == "interrupt":
                current_state = jarvis_svc.interrupt(session_id)
                await websocket.send_text(json.dumps({
                    "type": "state_changed",
                    "state": current_state.value,
                    "interrupted": True,
                }))

            elif msg_type == "emergency_stop":
                em = jarvis_svc.trigger_emergency_stop(triggered_by=user_id, reason=data.get("reason", "WebSocket Emergency Stop"))
                await websocket.send_text(json.dumps({
                    "type": "state_changed",
                    "state": JarvisState.SHUTDOWN.value,
                    "emergency": em,
                }))

            elif msg_type == "wake_word":
                audio_b64 = data.get("audio")
                text_hint = data.get("text_hint") or data.get("transcript")
                sample_rate = int(data.get("sample_rate", 16000))
                audio_bytes = base64.b64decode(audio_b64) if audio_b64 else None
                detection = jarvis_svc.wake_detector.detect(
                    audio_bytes=audio_bytes,
                    sample_rate=sample_rate,
                    transcript_hint=text_hint,
                )
                if detection.detected:
                    current_state = JarvisState.LISTENING
                    jarvis_svc.conversation_engine.update_state(session_id, current_state)
                    await websocket.send_text(json.dumps({
                        "type": "wake_word_detected",
                        "confidence": detection.confidence,
                        "matched_phrase": detection.matched_phrase,
                        "state": current_state.value,
                    }))
                else:
                    await websocket.send_text(json.dumps({
                        "type": "wake_word_rejected",
                        "confidence": detection.confidence,
                        "energy": detection.energy_level,
                        "state": current_state.value,
                    }))

            elif msg_type == "verify":
                audio_b64 = data.get("audio")
                if not audio_b64:
                    await websocket.send_text(json.dumps({"type": "error", "message": "Missing audio data"}))
                    continue
                audio_bytes = base64.b64decode(audio_b64)
                verdict = jarvis_svc.verify_speaker_voice(user_id=user_id, audio_bytes=audio_bytes)
                await websocket.send_text(json.dumps({
                    "type": "verification_result",
                    "verdict": verdict.outcome.value,
                    "similarity": verdict.similarity_score,
                    "liveness": verdict.liveness_score,
                    "is_spoof": verdict.is_spoof,
                    "message": verdict.message,
                }))

            elif msg_type in ("interact", "audio", "text"):
                t0 = time.time()
                query_text = data.get("query") or data.get("text") or data.get("text_input")
                audio_b64 = data.get("audio") or data.get("audio_base64") or data.get("data")
                voice_id = data.get("voice_id", "founders_calm")

                current_state = JarvisState.PROCESSING
                jarvis_svc.conversation_engine.update_state(session_id, current_state)
                await websocket.send_text(json.dumps({"type": "state_changed", "state": current_state.value}))

                if audio_b64:
                    audio_bytes = base64.b64decode(audio_b64)
                    turn_result = jarvis_svc.process_voice_turn(
                        user_id=user_id,
                        audio_bytes=audio_bytes,
                        session_id=session_id,
                        transcript_hint=query_text,
                        skip_wake_word_check=bool(data.get("skip_wake_word", True)),
                        voice_id=voice_id,
                    )
                elif query_text:
                    turn_result = jarvis_svc.process_text_turn(
                        user_id=user_id,
                        query=query_text,
                        session_id=session_id,
                        voice_id=voice_id,
                    )
                else:
                    await websocket.send_text(json.dumps({"type": "error", "message": "No audio or text provided"}))
                    continue

                transcript = turn_result.get("transcript", "")
                reply = turn_result.get("assistant_reply") or turn_result.get("assistant_response") or ""
                audio_res_b64 = turn_result.get("audio_base64")
                tool_called = turn_result.get("tool_called")
                tool_status = turn_result.get("tool_status")
                tool_result = turn_result.get("tool_result")

                if transcript:
                    await websocket.send_text(json.dumps({"type": "transcript", "text": transcript}))

                if tool_called:
                    await websocket.send_text(json.dumps({
                        "type": "tool_executed",
                        "tool": tool_called,
                        "status": tool_status,
                        "requires_ticket": turn_result.get("requires_ticket", False),
                        "ticket_id": turn_result.get("ticket_request_id"),
                        "result": tool_result,
                    }))

                current_state = JarvisState.SPEAKING
                jarvis_svc.conversation_engine.update_state(session_id, current_state)
                await websocket.send_text(json.dumps({
                    "type": "response",
                    "session_id": session_id,
                    "state": current_state.value,
                    "is_authenticated": turn_result.get("is_authenticated", False),
                    "detected_language": turn_result.get("detected_language", "en"),
                    "text": reply,
                    "audio": audio_res_b64,
                    "audio_format": "audio/wav" if audio_res_b64 else None,
                    "requires_ticket": turn_result.get("requires_ticket", False),
                    "ticket_request_id": turn_result.get("ticket_request_id"),
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }))

                current_state = JarvisState.STANDBY
                jarvis_svc.conversation_engine.update_state(session_id, current_state)
                await websocket.send_text(json.dumps({"type": "state_changed", "state": current_state.value}))

            elif msg_type == "alerts_check":
                alerts = jarvis_svc.get_proactive_alerts()
                await websocket.send_text(json.dumps({
                    "type": "proactive_alerts",
                    "total": len(alerts),
                    "alerts": [
                        {
                            "id": a.alert_id,
                            "type": a.alert_type,
                            "severity": a.severity,
                            "title": a.title,
                            "message": a.message,
                            "metric_value": a.metric_value,
                            "threshold_value": a.threshold_value,
                            "spoken_announcement": a.spoken_announcement,
                            "timestamp": a.timestamp,
                        }
                        for a in alerts
                    ],
                }))

            else:
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "message": f"Unsupported message type: '{msg_type}'",
                }))

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
