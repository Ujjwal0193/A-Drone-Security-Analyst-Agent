"""Per-track state machine (plan §5.6): debounce, dwell, hysteresis and grace period.

NEW -(min_frames)-> ENTERED -> DWELLING -(zone change)-> MOVED, and unseen -> EXITED.

Video supplies track ids; text mode matches by class and description. People are never
re-identified across tracks; vehicles merge only on an identical colour (and make) signature.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from core.schemas import Event
from core.zones import Line, Xy, crossed_inward

VEHICLES = frozenset({"car", "truck", "bus", "motorcycle", "bicycle"})
_PREFIX = {"person": "P", "animal": "A"}
_MAKE_NAMES = {"bmw": "BMW", "ford_f150": "Ford F150"}


@dataclass(frozen=True)
class TrackConfig:
    min_frames: int
    grace_s: float
    hysteresis_frames: int
    redwell_s: float = 30.0


VIDEO = TrackConfig(min_frames=3, grace_s=2.0, hysteresis_frames=3)
# Text frames are 4 s apart and every sentence is deliberate, so no debounce.
TEXT = TrackConfig(min_frames=1, grace_s=10.0, hysteresis_frames=1)


@dataclass(frozen=True)
class Observation:
    """One object in one frame. `zone` is already resolved (object zone, else camera zone)."""

    cls: str
    zone: str | None = None
    colour: str | None = None
    make: str | None = None
    track_id: int | None = None
    entity_id: str | None = None
    point: Xy | None = None  # ground contact point, video only
    crossed: bool = False  # the source already saw a fence crossing
    continuing: bool = False  # known to have been there all along: not a new visit


@dataclass(eq=False)
class Track:
    track_id: int
    entity_id: str
    cls: str
    colour: str | None
    make: str | None
    zone: str | None
    first_seen: datetime
    first_frame: int
    last_seen: datetime
    zone_since: datetime
    frame_id: int
    frames: int = 1
    confirmed: bool = False
    last_emit: datetime | None = None
    point: Xy | None = None
    crossed: bool = False  # crossed the fence in the latest frame
    pending_zone: str | None = None
    pending_since: datetime | None = None
    pending_count: int = 0
    continuing: bool = False

    @property
    def dwell_s(self) -> float:
        return (self.last_seen - self.zone_since).total_seconds()


@dataclass
class Update:
    events: list[Event] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)  # confirmed and seen in this frame
    entity_ids: list[str] = field(default_factory=list)  # one per observation, same order


def place(zone: str | None) -> str:
    return zone.replace("_", " ") if zone else "unknown location"


def describe(cls: str, colour: str | None = None, make: str | None = None) -> str:
    if cls == "person":
        return f"Person in {colour}" if colour else "Person"
    words = [colour]
    if make:
        words.append(_MAKE_NAMES.get(make, make.title()))
    if make != "ford_f150":
        words.append(cls)
    text = " ".join(w for w in words if w)
    return text[0].upper() + text[1:]


def _compatible(a: str | None, b: str | None) -> bool:
    return a is None or b is None or a == b


class EventBuilder:
    def __init__(self, config: TrackConfig = VIDEO, perimeter: Line | None = None):
        self.config = config
        self.perimeter = perimeter
        self.active: list[Track] = []
        self._counts: Counter[str] = Counter()
        self._tracks = 0
        self._events = 0

    def update(self, ts: datetime, frame_id: int, observations: list[Observation]) -> Update:
        out = Update()
        # A track seen again exactly at the grace period is still the same track.
        self._expire(ts, out, lambda gap: gap > self.config.grace_s)
        free = list(self.active)
        for obs in observations:
            track, moved = self._match(obs, free), False
            if track is None:
                track = self._start(ts, frame_id, obs)
            else:
                free.remove(track)
                moved = self._advance(track, ts, frame_id, obs)
            out.entity_ids.append(track.entity_id)
            self._emit(track, ts, moved, out)
        self._expire(ts, out, lambda gap: gap >= self.config.grace_s)
        return out

    def _expire(self, ts: datetime, out: Update, expired) -> None:
        for track in list(self.active):
            if track.last_seen < ts and expired((ts - track.last_seen).total_seconds()):
                self.active.remove(track)
                if track.confirmed:
                    out.events.append(self._event("EXITED", ts, track, track.frame_id))

    def _match(self, obs: Observation, free: list[Track]) -> Track | None:
        if obs.track_id is not None:
            return next((t for t in free if t.track_id == obs.track_id), None)
        candidates = [
            t
            for t in free
            if t.cls == obs.cls
            and _compatible(t.colour, obs.colour)
            and _compatible(t.make, obs.make)
        ]
        return max(
            candidates,
            key=lambda t: (t.zone == obs.zone, t.colour == obs.colour, t.last_seen),
            default=None,
        )

    def _start(self, ts: datetime, frame_id: int, obs: Observation) -> Track:
        self._tracks += 1
        track = Track(
            track_id=obs.track_id if obs.track_id is not None else self._tracks,
            entity_id=obs.entity_id or self._new_entity_id(obs),
            cls=obs.cls,
            colour=obs.colour,
            make=obs.make,
            zone=obs.zone,
            first_seen=ts,
            first_frame=frame_id,
            last_seen=ts,
            zone_since=ts,
            frame_id=frame_id,
            point=obs.point,
            crossed=obs.crossed,
            continuing=obs.continuing,
        )
        self.active.append(track)
        return track

    def _new_entity_id(self, obs: Observation) -> str:
        if obs.cls in VEHICLES and obs.colour:
            signature = f"V-{obs.cls}-{obs.colour}-{obs.make or 'unknown'}"
            if all(t.entity_id != signature for t in self.active):
                return signature
        prefix = "V" if obs.cls in VEHICLES else _PREFIX[obs.cls]
        self._counts[prefix] += 1
        return f"{prefix}-{self._counts[prefix]:03d}"

    def _advance(self, track: Track, ts: datetime, frame_id: int, obs: Observation) -> bool:
        crossing = obs.crossed
        if self.perimeter and track.point and obs.point:
            crossing = crossing or crossed_inward(self.perimeter, track.point, obs.point)
        track.crossed = crossing
        track.point = obs.point or track.point
        track.colour = track.colour or obs.colour
        track.make = track.make or obs.make
        track.last_seen = ts
        track.frame_id = frame_id
        track.frames += 1
        return self._change_zone(track, ts, obs.zone)

    def _emit(self, track: Track, ts: datetime, moved: bool, out: Update) -> None:
        if not track.confirmed:
            if track.frames < self.config.min_frames:
                return
            track.confirmed = True
            track.last_emit = ts
            out.events.append(self._event("ENTERED", track.first_seen, track, track.first_frame))
        elif moved:
            track.last_emit = ts
            out.events.append(self._event("MOVED", ts, track, track.frame_id))
        elif (ts - track.last_emit).total_seconds() >= self.config.redwell_s:
            track.last_emit = ts
            out.events.append(self._event("DWELLING", ts, track, track.frame_id))
        out.tracks.append(track)

    def _change_zone(self, track: Track, ts: datetime, zone: str | None) -> bool:
        """Apply hysteresis; True once the track has really moved."""
        if zone == track.zone:
            track.pending_zone, track.pending_count = None, 0
            return False
        if zone != track.pending_zone:
            track.pending_zone, track.pending_since, track.pending_count = zone, ts, 0
        track.pending_count += 1
        if track.pending_count < self.config.hysteresis_frames:
            return False
        track.zone, track.zone_since = zone, track.pending_since
        track.pending_zone, track.pending_count = None, 0
        return True

    def _event(self, kind: str, ts: datetime, track: Track, frame_id: int) -> Event:
        self._events += 1
        attributes = {"cls": track.cls, "colour": track.colour, "make": track.make}
        if track.continuing:
            attributes["continuing"] = True
        if kind in ("ENTERED", "MOVED"):
            attributes["log"] = (
                f"{describe(track.cls, track.colour, track.make)} spotted at "
                f"{place(track.zone)}, {ts:%H:%M}."
            )
        return Event(
            event_id=f"E-{self._events:05d}",
            ts=ts,
            type=kind,
            entity_id=track.entity_id,
            track_id=track.track_id,
            zone=track.zone,
            frame_id=frame_id,
            attributes=attributes,
            dwell_s=track.dwell_s,
        )
