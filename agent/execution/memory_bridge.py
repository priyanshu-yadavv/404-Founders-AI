"""
404 FOUNDERS — Autonomous Agent Memory & Knowledge Bridge
Connects Phase 14 autonomous tasks cleanly to ShortTermMemory, EpisodicMemory,
KnowledgeMemory, UserPreferenceMemory, and HybridMemoryRetrievalEngine while enforcing
tenant isolation, secret scrubbing, and untrusted-knowledge quarantine.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from database.connection import DatabaseManager
from memory.episodic.episodic_memory import EpisodicMemory
from memory.knowledge.knowledge_memory import KnowledgeMemory
from memory.retrieval.retrieval_engine import HybridMemoryRetrievalEngine
from memory.security import MemorySecurityManager
from memory.short_term.short_term_memory import ShortTermMemory
from memory.user_preferences import UserPreferenceMemory


class AutonomousMemoryBridge:
    """
    Privacy-aware memory adapter for multi-agent planning and execution.
    Never promotes unverified agent outputs into permanent KnowledgeMemory automatically.
    """

    def __init__(self, db_manager: Optional[DatabaseManager] = None) -> None:
        self.db = db_manager or DatabaseManager.get_instance()
        self.short_term = ShortTermMemory(self.db)
        self.episodic = EpisodicMemory(self.db)
        self.knowledge = KnowledgeMemory(self.db)
        self.preferences = UserPreferenceMemory(self.db)
        self.retrieval = HybridMemoryRetrievalEngine(self.db)

    def retrieve_task_context(self, user_id: str, objective: str, limit: int = 5) -> Dict[str, Any]:
        """Gather sanitized relevant knowledge, user preferences, and prior task episodes."""
        clean_obj, _ = MemorySecurityManager.scrub_secrets(objective)

        knowledge_hits: List[Dict[str, Any]] = []
        try:
            res = self.retrieval.search(user_id=user_id, query=clean_obj, limit=limit)
            for item in res:
                content_str = str(getattr(item, "content", item.get("content", "") if isinstance(item, dict) else ""))
                safe_c, _ = MemorySecurityManager.scrub_secrets(content_str)
                knowledge_hits.append({
                    "source": getattr(item, "source_layer", item.get("source_layer", "memory") if isinstance(item, dict) else "memory"),
                    "score": float(getattr(item, "score", item.get("score", 0.5) if isinstance(item, dict) else 0.5)),
                    "content": safe_c[:400],
                })
        except Exception:
            pass

        prefs: Dict[str, Any] = {}
        try:
            prefs = self.preferences.get_all_preferences(user_id)
        except Exception:
            prefs = {}

        past_episodes: List[Dict[str, Any]] = []
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT task_id, objective, status, completed_at
                    FROM autonomous_tasks
                    WHERE user_id = ? AND status IN ('COMPLETED', 'FAILED')
                    ORDER BY created_at DESC LIMIT 5
                    """,
                    (user_id,),
                )
                for r in cur.fetchall():
                    past_episodes.append({
                        "task_id": r[0],
                        "objective": r[1],
                        "status": r[2],
                        "completed_at": r[3],
                    })
        except Exception:
            pass

        return {
            "query": clean_obj,
            "knowledge_hits": knowledge_hits,
            "user_preferences": prefs,
            "recent_task_outcomes": past_episodes,
            "trusted_knowledge_auto_promotion": False,
        }

    def record_task_outcome(
        self,
        user_id: str,
        task_id: str,
        objective: str,
        summary: str,
        verified_by_review: bool,
        session_id: Optional[str] = None,
    ) -> None:
        """
        Persist sanitized task completion into EpisodicMemory and ShortTermMemory.
        Arbitrary/unreviewed outputs are marked clearly and NOT stored as trusted facts.
        """
        safe_summary, _ = MemorySecurityManager.scrub_secrets(summary)
        try:
            self.short_term.add_turn(
                user_id=user_id,
                session_id=session_id or f"auto_{task_id}",
                role="assistant",
                content=f"[Autonomous Task {task_id} | verified={verified_by_review}] {safe_summary[:500]}",
            )
        except Exception:
            pass

        try:
            self.episodic.record_event(
                user_id=user_id,
                event_type="autonomous_task_execution",
                summary=f"{objective[:120]} -> {safe_summary[:300]}",
                importance=0.8 if verified_by_review else 0.4,
                metadata={
                    "task_id": task_id,
                    "verified_by_review": bool(verified_by_review),
                },
            )
        except Exception:
            pass
