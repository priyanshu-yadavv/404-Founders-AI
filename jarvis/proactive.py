"""
404 FOUNDERS — Proactive Assistance & System Monitoring Engine
Monitors host hardware vitals, service health, repository workspace errors/changes,
and completed approval tickets with quiet hours, configurable categories, and throttling.

STRICT INVARIANTS:
1. Zero fabrication: Alerts trigger ONLY on real operating system/service state.
2. No unauthorized background actions or surveillance of unrelated user activity.
3. User can disable proactive assistance or toggle categories at any time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timezone
import time
from typing import Any, Dict, List, Optional
import uuid

from jarvis.models import ProactiveAlert
from personal_ai.system_monitor.system_info import SystemInfoProvider


ALL_PROACTIVE_CATEGORIES = [
    "SYSTEM_VITALS",
    "SERVICE_HEALTH",
    "DEV_WORKSPACE",
    "APPROVAL_UPDATES",
]


@dataclass
class ProactiveConfig:
    """User-controlled configuration for proactive notifications."""
    enabled: bool = True
    quiet_hours_enabled: bool = True
    quiet_hours_start: str = "22:00"
    quiet_hours_end: str = "08:00"
    ram_threshold_pct: float = 85.0
    cpu_threshold_pct: float = 85.0
    disk_threshold_gb: float = 10.0
    battery_low_threshold_pct: float = 20.0
    min_alert_interval_seconds: int = 300
    enabled_categories: List[str] = field(default_factory=lambda: list(ALL_PROACTIVE_CATEGORIES))

    @property
    def battery_threshold_pct(self) -> float:
        return self.battery_low_threshold_pct

    @battery_threshold_pct.setter
    def battery_threshold_pct(self, val: float) -> None:
        self.battery_low_threshold_pct = val


class ProactiveAssistanceEngine:
    """
    Proactive Assistance Engine.
    Inspects real host vitals, service readiness, dev workspace status, and approval updates.
    """

    def __init__(
        self,
        system_info_provider: Optional[SystemInfoProvider] = None,
        config: Optional[ProactiveConfig] = None,
        repo_assistant: Optional[Any] = None,
        approval_manager: Optional[Any] = None,
    ) -> None:
        self.sys_info = system_info_provider or SystemInfoProvider()
        self.config = config or ProactiveConfig()
        self.repo_assistant = repo_assistant
        self.approval_manager = approval_manager
        self._last_alert_times: Dict[str, float] = {}
        self._active_alerts: List[ProactiveAlert] = []

    def is_in_quiet_hours(self, current_dt: Optional[datetime] = None) -> bool:
        """Check if current time falls within configured quiet hours."""
        if not self.config.quiet_hours_enabled:
            return False

        now = (current_dt or datetime.now()).time()
        try:
            start_parts = [int(p) for p in self.config.quiet_hours_start.split(":")]
            end_parts = [int(p) for p in self.config.quiet_hours_end.split(":")]
            start_t = dtime(start_parts[0], start_parts[1])
            end_t = dtime(end_parts[0], end_parts[1])

            if start_t <= end_t:
                return start_t <= now <= end_t
            return now >= start_t or now <= end_t
        except Exception:
            return False

    is_quiet_hours = is_in_quiet_hours

    def _cat_enabled(self, cat: str) -> bool:
        return cat in self.config.enabled_categories

    def inspect_vitals_and_generate_alerts(
        self,
        service_health: Optional[Dict[str, bool]] = None,
    ) -> List[ProactiveAlert]:
        """
        Evaluate real telemetry, service health, dev workspace status, and approved tickets.
        Respects quiet hours, category switches, and throttling.
        """
        if not self.config.enabled or self.is_in_quiet_hours():
            return []

        now_epoch = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()
        new_alerts: List[ProactiveAlert] = []

        # 1. System Vitals (CPU, RAM, Battery, Disk)
        if self._cat_enabled("SYSTEM_VITALS"):
            try:
                summary = self.sys_info.get_system_summary()
                telemetry = self.sys_info.get_hardware_telemetry()

                ram_pct = summary.memory.percent_used_ram
                if ram_pct >= self.config.ram_threshold_pct and self._should_emit("MEMORY_HIGH", now_epoch):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="MEMORY_HIGH",
                            severity="HIGH" if ram_pct >= 92.0 else "MEDIUM",
                            title="Elevated RAM Utilization",
                            message=f"RAM is at {ram_pct:.1f}% ({summary.memory.used_ram_mb:.0f} / {summary.memory.total_ram_mb:.0f} MB).",
                            timestamp=now_iso,
                            suggested_action="Ask JARVIS to show top memory consumers.",
                            metric_value=round(ram_pct, 1),
                            threshold_value=self.config.ram_threshold_pct,
                        )
                    )
                    self._record_emitted("MEMORY_HIGH", now_epoch)

                cpu_pct = summary.cpu.usage_percent_overall
                if cpu_pct >= self.config.cpu_threshold_pct and self._should_emit("CPU_HIGH", now_epoch):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="CPU_HIGH",
                            severity="HIGH" if cpu_pct >= 95.0 else "MEDIUM",
                            title="High CPU Activity",
                            message=f"CPU load is elevated at {cpu_pct:.1f}%.",
                            timestamp=now_iso,
                            suggested_action="Inspect active processes.",
                            metric_value=round(cpu_pct, 1),
                            threshold_value=self.config.cpu_threshold_pct,
                        )
                    )
                    self._record_emitted("CPU_HIGH", now_epoch)

                battery_pct = telemetry.get("battery_percent")
                if (
                    battery_pct is not None
                    and battery_pct <= self.config.battery_low_threshold_pct
                    and self._should_emit("BATTERY_LOW", now_epoch)
                ):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="BATTERY_LOW",
                            severity="HIGH" if battery_pct <= 10.0 else "MEDIUM",
                            title="Low Battery Warning",
                            message=f"Battery level is at {battery_pct}%.",
                            timestamp=now_iso,
                            suggested_action="Connect AC power.",
                            metric_value=float(battery_pct),
                            threshold_value=self.config.battery_low_threshold_pct,
                        )
                    )
                    self._record_emitted("BATTERY_LOW", now_epoch)

                disk_free_gb = min((p.free_gb for p in summary.storage), default=50.0)
                if disk_free_gb <= self.config.disk_threshold_gb and self._should_emit("DISK_LOW", now_epoch):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="DISK_LOW",
                            severity="HIGH",
                            title="Low Disk Storage",
                            message=f"Available disk space is {disk_free_gb:.1f} GB.",
                            timestamp=now_iso,
                            suggested_action="Check temporary artifacts or old checkpoints.",
                            metric_value=round(disk_free_gb, 1),
                            threshold_value=self.config.disk_threshold_gb,
                        )
                    )
                    self._record_emitted("DISK_LOW", now_epoch)
            except Exception:
                pass

        # 2. Failed Service Health Alerts
        if self._cat_enabled("SERVICE_HEALTH") and service_health:
            failed = [name for name, ok in service_health.items() if not ok]
            if failed and self._should_emit("SERVICE_DEGRADED", now_epoch):
                new_alerts.append(
                    ProactiveAlert(
                        alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                        category="SERVICE_DEGRADED",
                        severity="MEDIUM",
                        title="Subsystem Availability Notice",
                        message=f"Unavailable components detected: {', '.join(failed)}.",
                        timestamp=now_iso,
                        suggested_action="Open Voice/System Settings to inspect hardware or service status.",
                    )
                )
                self._record_emitted("SERVICE_DEGRADED", now_epoch)

        # 3. Development Workspace Summary
        if self._cat_enabled("DEV_WORKSPACE") and self.repo_assistant is not None:
            try:
                git_st = self.repo_assistant.get_git_status()
                dirty_cnt = len(git_st.modified_files) + len(git_st.untracked_files)
                if dirty_cnt > 0 and self._should_emit("DEV_CHANGES_PENDING", now_epoch):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="DEV_WORKSPACE",
                            severity="LOW",
                            title="Uncommitted Workspace Changes",
                            message=f"Branch '{git_st.branch}' has {len(git_st.modified_files)} modified and {len(git_st.untracked_files)} untracked files.",
                            timestamp=now_iso,
                            suggested_action="Ask JARVIS for a git status or test suite check.",
                            metric_value=float(dirty_cnt),
                        )
                    )
                    self._record_emitted("DEV_CHANGES_PENDING", now_epoch)
            except Exception:
                pass

        # 4. Pending / Approved Approval Updates
        if self._cat_enabled("APPROVAL_UPDATES") and self.approval_manager is not None:
            try:
                pending = self.approval_manager.list_pending_tickets()
                if pending and self._should_emit("APPROVAL_PENDING", now_epoch):
                    new_alerts.append(
                        ProactiveAlert(
                            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
                            category="APPROVAL_UPDATES",
                            severity="MEDIUM",
                            title="Pending Operator Approval",
                            message=f"{len(pending)} tool action(s) awaiting operator ticket confirmation.",
                            timestamp=now_iso,
                            suggested_action="Review and approve/reject pending tickets in JARVIS Command Center.",
                            metric_value=float(len(pending)),
                        )
                    )
                    self._record_emitted("APPROVAL_PENDING", now_epoch)
            except Exception:
                pass

        self._active_alerts.extend(new_alerts)
        return new_alerts

    def get_active_alerts(self) -> List[ProactiveAlert]:
        return [a for a in self._active_alerts if not a.is_dismissed]

    def dismiss_alert(self, alert_id: str) -> bool:
        for a in self._active_alerts:
            if a.alert_id == alert_id:
                a.is_dismissed = True
                return True
        return False

    def _should_emit(self, category: str, now_epoch: float) -> bool:
        last = self._last_alert_times.get(category, 0.0)
        return (now_epoch - last) >= self.config.min_alert_interval_seconds

    def _record_emitted(self, category: str, now_epoch: float) -> None:
        self._last_alert_times[category] = now_epoch
