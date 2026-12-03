"""
404 FOUNDERS — Real-Time WebSocket Handler for Phase 14 Autonomous Agents
Streams live task lifecycle updates, subtask execution progress, inter-agent protocol
messages, approval checkpoints, and emergency stop events over /ws/v1/agents.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import time
from typing import Any, Dict

from fastapi import WebSocket, WebSocketDisconnect
from agent.execution.orchestrator import AutonomousOrchestrator


async def handle_agent_websocket_session(
    websocket: WebSocket,
    services: Dict[str, Any],
) -> None:
    """Handle real-time WebSocket stream for Phase 14 Autonomous Orchestrator (/ws/v1/agents)."""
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

    orch: AutonomousOrchestrator = services.get("autonomous_orchestrator") or AutonomousOrchestrator.get_instance(
        db_manager=services.get("db_manager"),
        controller=services.get("personal_ai_controller"),
        central_router=services.get("central_router"),
    )
    services["autonomous_orchestrator"] = orch

    loop = asyncio.get_running_loop()
    outbound_queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=100)

    def _on_orch_event(evt: Dict[str, Any]) -> None:
        try:
            loop.call_soon_threadsafe(outbound_queue.put_nowait, evt)
        except Exception:
            pass

    orch.register_listener(_on_orch_event)

    async def _sender_task() -> None:
        while True:
            evt = await outbound_queue.get()
            await websocket.send_text(json.dumps(evt))

    sender = asyncio.create_task(_sender_task())

    await websocket.send_text(json.dumps({
        "type": "connected",
        "user_id": user_id,
        "status": orch.get_status(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }))

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except Exception:
                await websocket.send_text(json.dumps({"type": "error", "message": "Malformed JSON payload"}))
                continue

            mtype = data.get("type", "status")
            if mtype == "ping":
                await websocket.send_text(json.dumps({"type": "pong", "timestamp": time.time()}))
            elif mtype == "status":
                await websocket.send_text(json.dumps({"type": "orchestrator_status", "status": orch.get_status()}))
            elif mtype == "list_tasks":
                await websocket.send_text(json.dumps({"type": "tasks_snapshot", "tasks": orch.list_tasks(limit=25)}))
            elif mtype == "emergency_stop":
                res = orch.emergency_stop(triggered_by=user_id, reason=data.get("reason", "WS Agent Emergency Stop"))
                await websocket.send_text(json.dumps({"type": "emergency_stop_ack", **res}))
            else:
                await websocket.send_text(json.dumps({"type": "error", "message": f"Unsupported agent message type: '{mtype}'"}))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        orch.unregister_listener(_on_orch_event)
        sender.cancel()
