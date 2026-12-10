"""Turn each segment's tracks into events, entities and the property database (plan §5.0).

The tracker's state is reset per segment; re-ID (done before this) is what carries a vehicle
from one segment to the next. The engine, rules and safety guard are the same code as in text
mode.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from core.engine import Engine
from core.events import VIDEO, Observation, describe, place
from core.index import Index
from core.manifest import DayManifest, Segment
from core.rules import load_rules
from core.schemas import Detection, Entity, FrameRecord, TelemetryPacket
from core.sync import match_telemetry
from core.zones import ClipZones, bottom_centre, resolve_zone, zone_at
from perception import timeline
from perception.tracks import Track
from sim.telemetry_gen import BatteryDrop, generate_telemetry

HEARTBEAT_S = 5.0
ARRIVAL_SPACING_S = 3.0
SEGMENT_TRACKS = 100_000  # tracker ids restart in every segment


@dataclass(frozen=True)
class Seen:
    """What re-ID and the attribute reader know about one track."""

    entity_id: str
    colour: str | None = None
    continuing: bool = False


@dataclass
class SegmentData:
    segment: Segment
    frame_size: tuple[int, int]
    samples: list[float]  # clip seconds of every frame given to the tracker
    tracks: list[Track]
    zones: ClipZones
    vehicles: dict[int, Seen] = field(default_factory=dict)  # by track_id
    colours: dict[int, str] = field(default_factory=dict)  # people and animals, by track_id


@dataclass(frozen=True)
class Box:
    track_id: int
    entity_id: str
    cls: str
    conf: float
    bbox: tuple[float, float, float, float]
    object_zone: str | None
    colour: str | None


@dataclass
class Frame:
    frame_id: int
    segment: str
    t: float
    ts: datetime
    camera_zone: str
    boxes: list[Box]


@dataclass
class DayResult:
    engine: Engine
    frames: dict[int, Frame]
    indexed: list[int]  # frame ids that get a thumbnail and a database row
    telemetry: list[TelemetryPacket]


def simulate(day: DayManifest, segments: list[SegmentData]) -> DayResult:
    engine = Engine(load_rules(), config=VIDEO)
    drops = [BatteryDrop(datetime.combine(day.date, d.at), d.level) for d in day.battery_drops]
    telemetry = generate_telemetry(timeline.flight_windows(day), battery_drops=drops)
    frames: dict[int, Frame] = {}
    sampled: set[int] = set()
    own_ids = {"P": 0, "A": 0}
    parked: set[int] = set()  # event track ids
    ordered = sorted(segments, key=lambda d: d.segment.property_start)
    for number, data in enumerate(ordered, start=1):
        s = data.segment
        engine.builder.perimeter = data.zones.perimeter
        seen = dict(data.vehicles)
        by_time: dict[float, list[tuple[Track, object]]] = {}
        for track in data.tracks:
            if track.track_id not in seen:  # people and animals: this track only
                prefix = "A" if track.cls == "animal" else "P"
                own_ids[prefix] += 1
                colour = data.colours.get(track.track_id)
                seen[track.track_id] = Seen(f"{prefix}-{own_ids[prefix]:03d}", colour)
            if track.cls not in ("person", "animal") and track.stationary:
                parked.add(number * SEGMENT_TRACKS + track.track_id)
            for det in track.dets:
                by_time.setdefault(det.t, []).append((track, det))

        start = timeline.property_ts(day.date, s, s.clip_start_s)
        end = timeline.segment_end(day.date, s)
        packets = [p for p in telemetry if start <= p.ts <= end]
        fed = 0
        every_second = timeline.sample_frames(
            data.samples, timeline.INDEX_FPS, s.clip_start_s, s.clip_end_s
        )
        for position, t in enumerate(data.samples):
            frame_id = len(frames) + 1
            ts = timeline.property_ts(day.date, s, t)
            while fed < len(packets) and packets[fed].ts <= ts:
                engine.telemetry(packets[fed])
                fed += 1
            boxes, observations = [], []
            for track, det in by_time.get(t, []):
                who = seen[track.track_id]
                point = bottom_centre(det.bbox)
                object_zone = zone_at(point, data.zones.zones)
                boxes.append(
                    Box(
                        number * SEGMENT_TRACKS + track.track_id,
                        who.entity_id,
                        track.cls,
                        det.conf,
                        det.bbox,
                        object_zone,
                        who.colour,
                    )
                )
                observations.append(
                    Observation(
                        cls=track.cls,
                        zone=resolve_zone(object_zone, s.camera_zone),
                        colour=who.colour,
                        track_id=boxes[-1].track_id,
                        entity_id=who.entity_id,
                        point=point,
                        continuing=who.continuing,
                    )
                )
            frames[frame_id] = Frame(frame_id, s.id, t, ts, s.camera_zone, boxes)
            engine.frame(frame_id, ts, observations)
            if position in every_second:
                sampled.add(frame_id)
        engine.end_view()

    for event in engine.events:
        if event.type == "ENTERED" and event.track_id in parked:  # it did not just arrive
            who = describe(event.attributes["cls"], event.attributes["colour"])
            event.attributes["parked"] = True
            event.attributes["log"] = f"{who} parked at {place(event.zone)}, {event.ts:%H:%M}."
    evidence = {e.frame_id for e in engine.events if e.frame_id in frames}
    evidence |= {f for alert in engine.alerts for f in alert.evidence_frames if f in frames}
    return DayResult(engine, frames, sorted(sampled | evidence), telemetry)


def choose_captions(
    frames: list[tuple[int, float]], arrivals: set[int], required: set[int]
) -> list[int]:
    """Frames of one segment worth captioning: a heartbeat, new arrivals and evidence."""
    chosen, last = [], None
    for frame_id, t in frames:
        waited = None if last is None else t - last
        if (
            waited is None
            or frame_id in required
            or waited >= HEARTBEAT_S - timeline.EPSILON
            or (frame_id in arrivals and waited >= ARRIVAL_SPACING_S - timeline.EPSILON)
        ):
            chosen.append(frame_id)
            last = t
    return chosen


def link_captions(frame_ids: list[int], captioned: set[int]) -> dict[int, int]:
    """Point every uncaptioned frame of a segment at the caption before it."""
    refs, last = {}, None
    for frame_id in frame_ids:
        if frame_id in captioned:
            last = frame_id
        elif last is not None:
            refs[frame_id] = last
    return refs


def write_db(
    path: Path,
    day: DayManifest,
    result: DayResult,
    captions: dict[int, str],
    refs: dict[int, int],
    thumbs: dict[int, str],
    clips: dict[str, str],
    entity_attributes: dict[str, dict] | None = None,
    embeddings: dict[str, tuple[float, ...]] | None = None,
) -> None:
    """Replace the database. Everything is derived, so a rerun gives the same rows."""
    attributes, embeddings = entity_attributes or {}, embeddings or {}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    engine = result.engine
    with Index(path) as index:
        for s in day.segments:
            index.add_segment(
                segment_id=s.id,
                start=timeline.property_ts(day.date, s, s.clip_start_s),
                end=timeline.segment_end(day.date, s),
                camera_zone=s.camera_zone,
                label=s.label,
                replay_of=s.replay_of,
                note=s.note,
                clip=clips.get(s.id),
            )
        for packet in result.telemetry:
            index.add_telemetry(packet)
        for frame_id in result.indexed:
            frame = result.frames[frame_id]
            packet, stale = match_telemetry(frame.ts, result.telemetry)
            index.add_frame(
                FrameRecord(
                    frame_id=frame_id,
                    ts=frame.ts,
                    source="video",
                    segment_id=frame.segment,
                    camera_zone=frame.camera_zone,
                    caption=captions.get(frame_id, ""),
                    thumb_path=thumbs.get(frame_id),
                    telemetry_ref=packet.ts.isoformat(timespec="seconds") if packet else None,
                    telemetry_stale=stale,
                ),
                alt_m=packet.alt_m if packet else None,
                battery=packet.battery if packet else None,
                caption_ref=refs.get(frame_id),
            )
            for box in frame.boxes:
                index.add_detection(
                    Detection(
                        frame_id=frame_id,
                        cls=box.cls,
                        conf=round(box.conf, 3),
                        bbox=tuple(round(v, 1) for v in box.bbox),
                        track_id=box.track_id,
                        object_zone=box.object_zone,
                        colour=box.colour,
                    ),
                    entity_id=box.entity_id,
                )
        for entity_id, entity in engine.entities.items():
            update: dict = {"attributes": entity.attributes | attributes.get(entity_id, {})}
            if entity_id in embeddings:
                update["emb"] = list(embeddings[entity_id])
            index.add_entity(Entity.model_validate(entity.model_dump() | update))
        for event in engine.events:
            index.add_event(event)
        for alert in engine.alerts:
            index.add_alert(alert)
