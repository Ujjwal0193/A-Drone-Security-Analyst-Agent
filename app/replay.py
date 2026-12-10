"""Replay helpers for the live monitor (no Streamlit here, so they are unit-tested).

The replay clock is "compressed": it runs through the segments back to back and skips the gaps
between them, so playhead second t maps to a property time inside one segment.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache

from core.rules import load_rules
from core.safety import BLOCKING
from core.schemas import Alert, TelemetryPacket
from core.zones import distance_m, load_property_map

SEVERITY_ORDER = ("LOW", "MED", "HIGH", "CRITICAL")


@dataclass(frozen=True)
class Span:
    segment_id: str
    start: datetime
    end: datetime
    label: str
    clip: str

    @property
    def seconds(self) -> int:
        return int((self.end - self.start).total_seconds())


def spans(segments: list[dict]) -> list[Span]:
    rows = [
        Span(
            segment_id=s["segment_id"],
            start=datetime.fromisoformat(s["start"]),
            end=datetime.fromisoformat(s["end"]),
            label=s.get("label") or "",
            clip=s.get("clip") or "",
        )
        for s in segments
    ]
    return sorted(rows, key=lambda s: s.start)


def total_seconds(spans: list[Span]) -> int:
    return sum(s.seconds for s in spans)


def at_playhead(spans: list[Span], t: float) -> tuple[Span, datetime]:
    """The segment and property time at playhead second t (clamped to the day)."""
    t = min(max(t, 0), total_seconds(spans))
    offset = 0
    for i, span in enumerate(spans):
        last = i == len(spans) - 1
        if t < offset + span.seconds or last:
            return span, span.start + timedelta(seconds=t - offset)
        offset += span.seconds
    raise ValueError("no segments")


def playhead_of(spans: list[Span], ts: datetime) -> float:
    """Inverse of at_playhead. A time between segments maps to the next segment's start."""
    offset = 0
    for span in spans:
        if ts < span.start:
            return offset
        if ts <= span.end:
            return offset + (ts - span.start).total_seconds()
        offset += span.seconds
    return offset


def _raised(alert: Alert) -> datetime:
    return alert.raised_at or alert.ts


def override_at(alert: Alert, alerts: list[Alert]) -> datetime | None:
    """When the safety override of this alert took effect: at its raise, or when the blocking
    safety condition started while the alert was live."""
    if not alert.overridden_by_safety:
        return None
    raised = _raised(alert)
    blocking = sorted(_raised(a) for a in alerts if a.rule_id in BLOCKING)
    if any(b <= raised for b in blocking):
        return raised
    later = [b for b in blocking if b > raised]
    return later[0] if later else raised


@cache
def _default_actions() -> dict[str, str | None]:
    return {r.rule_id: r.default_drone_action for r in load_rules()}


def as_of(alert: Alert, alerts: list[Alert], now: datetime) -> Alert:
    """The alert as an operator saw it at `now`: before the override, with the rule's action."""
    when = override_at(alert, alerts)
    if when is None or now >= when:
        return alert
    action = _default_actions().get(alert.rule_id)
    if action:
        action = action.format(entity=alert.entity_id or "", zone=alert.zone or "")
    reason = alert.reason.split(" Safety override (")[0]
    return alert.model_copy(
        update={"overridden_by_safety": False, "drone_action": action, "reason": reason}
    )


@dataclass
class Incident:
    incident_id: str
    rule_id: str
    severity: str
    zone: str | None
    first: datetime
    last: datetime
    alerts: list[Alert]


def incidents(visible: list[Alert]) -> list[Incident]:
    """Alerts grouped by incident, newest incident first, each at its highest severity."""
    groups: dict[str, list[Alert]] = {}
    for alert in visible:
        groups.setdefault(alert.incident_id or alert.alert_id, []).append(alert)
    found = []
    for incident_id, members in groups.items():
        members = sorted(members, key=lambda a: a.ts)
        found.append(
            Incident(
                incident_id=incident_id,
                rule_id=members[0].rule_id,
                severity=max((a.severity for a in members), key=SEVERITY_ORDER.index),
                zone=members[0].zone,
                first=members[0].ts,
                last=members[-1].ts,
                alerts=members,
            )
        )
    return sorted(found, key=lambda i: max(_raised(a) for a in i.alerts), reverse=True)


def dock_distance_m(packet: TelemetryPacket) -> float:
    return distance_m((packet.lat, packet.lon), tuple(load_property_map()["dock"]))
