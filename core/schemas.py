"""Data contracts (plan §4.2). Field names are shared by every later module; don't rename them.

All timestamps are naive property-local time (Asia/Kolkata), so ISO strings sort correctly.
"""

from datetime import datetime, time
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, Field

PROPERTY_TZ = ZoneInfo("Asia/Kolkata")


def _to_property_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(PROPERTY_TZ).replace(tzinfo=None)


Timestamp = Annotated[datetime, AfterValidator(_to_property_time)]
ObjectClass = Literal["person", "car", "truck", "bus", "motorcycle", "bicycle", "animal"]
Source = Literal["video", "text"]
Severity = Literal["LOW", "MED", "HIGH", "CRITICAL"]
DroneStatus = Literal["docked", "launching", "flying", "rtd", "charging"]
EventType = Literal["ENTERED", "DWELLING", "MOVED", "EXITED", "SAFETY"]


class TelemetryPacket(BaseModel):
    ts: Timestamp
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    alt_m: float
    heading: float
    battery: float = Field(ge=0, le=100)
    camera_zone: str
    status: DroneStatus


class TextFrame(BaseModel):
    """One line of a scenario's frames.jsonl (plan §2.3)."""

    frame_id: int
    ts: Timestamp
    desc: str


class FrameRecord(BaseModel):
    frame_id: int
    ts: Timestamp
    source: Source
    segment_id: str | None = None
    camera_zone: str | None = None
    caption: str = ""
    thumb_path: str | None = None
    telemetry_ref: str | None = None
    telemetry_stale: bool = False


class Detection(BaseModel):
    frame_id: int
    cls: ObjectClass
    conf: float = Field(ge=0, le=1)
    bbox: tuple[float, float, float, float] | None = None
    track_id: int | None = None
    object_zone: str | None = None
    colour: str | None = None
    crop_path: str | None = None


class Entity(BaseModel):
    entity_id: str
    cls: ObjectClass
    attributes: dict[str, Any] = Field(default_factory=dict)
    emb: list[float] | None = None
    first_seen: Timestamp
    last_seen: Timestamp
    visits: int = 1
    tag: Literal["unknown", "whitelisted"] = "unknown"


class Event(BaseModel):
    event_id: str
    ts: Timestamp
    type: EventType
    entity_id: str | None = None
    track_id: int | None = None
    zone: str | None = None
    frame_id: int | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    dwell_s: float = 0.0


class TimeWindow(BaseModel):
    """A window that may wrap midnight (22:00-05:00). days: 0=Monday; None means every day."""

    start: time
    end: time
    days: list[int] | None = None


class Rule(BaseModel):
    rule_id: str
    name: str
    source: Literal["builtin", "owner"]
    classes: list[ObjectClass] = Field(default_factory=list)
    zones: list[str] = Field(default_factory=list)
    time_window: TimeWindow | None = None
    min_dwell_s: float | None = None
    min_visits: int | None = None
    exclude_whitelisted: bool = True
    severity: Severity
    default_drone_action: str | None = None
    default_human_action: str | None = None
    enabled: bool = True
    category: Literal["security", "safety"] = "security"
    params: dict[str, Any] = Field(default_factory=dict)  # per-rule extras, see rules/builtin.yaml


class Alert(BaseModel):
    alert_id: str
    ts: Timestamp
    rule_id: str
    severity: Severity
    entity_id: str | None = None
    zone: str | None = None
    reason: str = ""
    drone_action: str | None = None
    human_action: str | None = None
    evidence_frames: list[int] = Field(default_factory=list)
    status: Literal["open", "ack", "closed"] = "open"
    source: Literal["rule", "agent"] = "rule"
    overridden_by_safety: bool = False
    message: str = ""  # the one-line alert, e.g. "Person loitering at main gate, 00:01."
    incident_id: str | None = None
    # when the system raised it; ts is when the subject was first seen (can be earlier)
    raised_at: Timestamp | None = None


class ExpectedAlert(BaseModel):
    """Ground truth in a scenario's expected.json. ts is matched within ±5 s."""

    rule_id: str
    severity: Severity
    ts: Timestamp
    drone_action: str | None


class Expected(BaseModel):
    alerts: list[ExpectedAlert]
