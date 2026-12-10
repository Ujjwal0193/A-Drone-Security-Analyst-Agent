"""Declarative rules (plan §5.9): loading, conditions, and alert hygiene."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from core.events import place
from core.schemas import Alert, Rule, TelemetryPacket, TimeWindow
from core.zones import distance_m, inside_boundary

BUILTIN = Path(__file__).resolve().parents[1] / "rules" / "builtin.yaml"
SEVERITIES = ("LOW", "MED", "HIGH", "CRITICAL")
COOLDOWN_S = 300
INCIDENT_WINDOW_S = 300
AIRBORNE = ("launching", "flying", "rtd")


def load_rules(path: Path = BUILTIN) -> list[Rule]:
    return [Rule(source="builtin", **entry) for entry in yaml.safe_load(Path(path).read_text())]


def in_window(ts: datetime, window: TimeWindow) -> bool:
    """Start is inclusive, end exclusive. A window that wraps midnight belongs to its first day."""
    clock, day = ts.time(), ts
    if window.start <= window.end:
        inside = window.start <= clock < window.end
    else:
        inside = clock >= window.start or clock < window.end
        if clock < window.end:
            day = ts - timedelta(days=1)
    return inside and (window.days is None or day.weekday() in window.days)


def trigger_of(rule: Rule) -> str:
    if "trigger" in rule.params:
        return rule.params["trigger"]
    if rule.min_visits:
        return "visits"
    return "dwell" if rule.min_dwell_s is not None else "arrival"


def applies(rule: Rule, cls: str, zone: str | None, ts: datetime) -> bool:
    return (
        (not rule.classes or cls in rule.classes)
        and (not rule.zones or zone in rule.zones)
        and (rule.time_window is None or in_window(ts, rule.time_window))
    )


def dwell_verdict(rule: Rule, dwell_s: float, ts: datetime) -> tuple[str, str] | None:
    """(severity, reason) if the dwell is long enough, with night and escalation variants."""
    threshold, severity, note = rule.min_dwell_s, rule.severity, ""
    night = rule.params.get("night")
    if night and in_window(ts, TimeWindow(start=night["start"], end=night["end"])):
        threshold, severity, note = night["min_dwell_s"], night["severity"], " at night"
    escalate = rule.params.get("escalate")
    if escalate and dwell_s >= escalate["after_s"]:
        severity = escalate["severity"]
    if dwell_s < threshold:
        return None
    return severity, f"In the same zone for {dwell_s:.0f} s{note} (threshold {threshold:.0f} s)."


def safety_conditions(
    packet: TelemetryPacket, rules: dict[str, Rule], property_map: dict
) -> dict[str, str]:
    """Safety conditions that hold for this packet, as {rule_id: reason}."""
    if packet.status not in AIRBORNE:
        return {}
    found = {}
    position = (packet.lat, packet.lon)

    limit = rules["LOW_BATTERY"].params["max_battery"]
    if packet.battery <= limit:
        found["LOW_BATTERY"] = f"Battery {packet.battery:.0f}% is at or below {limit}%."

    p = rules["RTD_FEASIBILITY"].params
    metres = distance_m(position, tuple(property_map["dock"]))
    needed = metres / p["cruise_mps"] * p["drain_pct_per_s"] + p["margin_pct"]
    if needed >= packet.battery:
        found["RTD_FEASIBILITY"] = (
            f"Returning {metres:.0f} m needs {needed:.1f}% with margin; "
            f"{packet.battery:.1f}% remains."
        )

    if not inside_boundary(position, property_map["boundary"]):
        found["GEOFENCE"] = (
            f"Position {packet.lat:.5f}, {packet.lon:.5f} is outside the property boundary."
        )

    band = rules["ALTITUDE"].params
    if packet.status == "flying" and not band["min_m"] <= packet.alt_m <= band["max_m"]:
        found["ALTITUDE"] = (
            f"Altitude {packet.alt_m:.1f} m is outside {band['min_m']}-{band['max_m']} m."
        )
    return found


def message(template: str, zone: str | None, ts: datetime, **values) -> str:
    return f"{template.format(**values)} at {place(zone)}, {ts:%H:%M}."


@dataclass
class _Seen:
    position: int
    last: datetime


class AlertBook:
    """Dedup with a sliding cooldown, escalation in place, and incident grouping.

    A condition that keeps being offered never repeats; it raises again only after it has been
    quiet for the cooldown.
    """

    def __init__(self, cooldown_s: float = COOLDOWN_S):
        self.cooldown_s = cooldown_s
        self.alerts: list[Alert] = []
        self._seen: dict[tuple, _Seen] = {}
        self._incidents: dict[tuple, tuple[str, datetime]] = {}
        self._incident_count = 0

    def offer(self, draft: Alert, key: tuple, now: datetime, category: str) -> Alert | None:
        """Return the new alert, or None if it was folded into an existing one."""
        seen = self._seen.get(key)
        if seen and (now - seen.last).total_seconds() < self.cooldown_s:
            seen.last = now
            self._escalate(seen.position, draft)
            return None
        alert = draft.model_copy(
            update={
                "alert_id": f"AL-{len(self.alerts) + 1:04d}",
                "raised_at": now,
                "incident_id": self._incident(draft, now, category),
            }
        )
        self._seen[key] = _Seen(len(self.alerts), now)
        self.alerts.append(alert)
        return alert

    def _escalate(self, position: int, draft: Alert) -> None:
        old = self.alerts[position]
        if SEVERITIES.index(draft.severity) <= SEVERITIES.index(old.severity):
            return
        reason = f"{old.reason} Escalated from {old.severity}: {draft.reason}"
        frames = sorted({*old.evidence_frames, *draft.evidence_frames})
        self.alerts[position] = old.model_copy(
            update={"severity": draft.severity, "reason": reason, "evidence_frames": frames}
        )

    def _incident(self, alert: Alert, now: datetime, category: str) -> str:
        """Alerts of one kind in one place, close together in time, are one incident."""
        group = ("safety",) if category == "safety" else ("security", alert.zone)
        current = self._incidents.get(group)
        if current and (now - current[1]).total_seconds() <= INCIDENT_WINDOW_S:
            incident = current[0]
        else:
            self._incident_count += 1
            incident = f"I-{self._incident_count:03d}"
        self._incidents[group] = (incident, now)
        return incident
