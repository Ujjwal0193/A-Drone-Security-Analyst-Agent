"""The core behaviour the video day needs on top of the text scenarios."""

from datetime import datetime, timedelta

from agent.tools import Toolbox
from core.engine import Engine
from core.events import VIDEO, Observation
from core.index import Index
from core.rules import load_rules
from core.schemas import FrameRecord, TelemetryPacket

T0 = datetime(2026, 12, 10, 10, 0, 0)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def car(track_id, **kw):
    return Observation(cls="car", zone="parking", track_id=track_id, entity_id="V-001", **kw)


def see(engine, start_s, obs):
    """Show one object for three samples, enough to be confirmed."""
    updates = [engine.frame(int(start_s * 5) + i, at(start_s + i * 0.2), [obs]) for i in range(3)]
    return [e for u in updates for e in u.events]


def packet(ts):
    return TelemetryPacket(
        ts=ts,
        lat=20.2596,
        lon=84.9012,
        alt_m=30,
        heading=90,
        battery=90,
        camera_zone="parking",
        status="flying",
    )


def test_a_return_after_the_visit_gap_counts_a_second_visit():
    engine = Engine(load_rules(), config=VIDEO)
    see(engine, 0, car(1))
    engine.end_view()
    see(engine, 3600, car(2))
    assert engine.entities["V-001"].visits == 2


def test_a_vehicle_that_never_left_is_not_a_second_visit():
    engine = Engine(load_rules(), config=VIDEO)
    see(engine, 0, car(1))
    engine.end_view()
    see(engine, 3600, car(2, continuing=True))
    entity = engine.entities["V-001"]
    assert (entity.visits, entity.last_seen) == (1, at(3600.4))


def test_ending_a_view_drops_tracks_without_claiming_they_left():
    engine = Engine(load_rules(), config=VIDEO)
    see(engine, 0, car(1))
    engine.end_view()
    events = see(engine, 3600, car(2))
    assert [e.type for e in engine.events] == ["ENTERED", "ENTERED"]
    assert [e.type for e in events] == ["ENTERED"]


def test_a_gap_between_views_is_not_a_lost_feed_or_lost_telemetry():
    engine = Engine(load_rules(), config=VIDEO)
    for second in range(0, 3):
        engine.telemetry(packet(at(second)))
        engine.frame(second, at(second), [])
    engine.end_view()
    for second in range(12, 15):
        engine.telemetry(packet(at(second)))
        engine.frame(second, at(second), [])
    assert engine.alerts == []


def test_an_uncaptioned_frame_shows_the_caption_it_is_linked_to(tmp_path):
    with Index(tmp_path / "a.db") as index:
        index.add_frame(FrameRecord(frame_id=1, ts=at(0), source="video", caption="A blue car."))
        index.add_frame(FrameRecord(frame_id=2, ts=at(1), source="video"), caption_ref=1)
        shown = Toolbox(index).call("get_frame", {"frame_id": 2})
        assert "A blue car." in shown["caption"]
        assert shown["caption_from_frame"] == 1
        assert [f["frame_id"] for f in index.search("blue car")] == [1]


def test_an_older_database_gains_the_caption_ref_column(tmp_path):
    path = tmp_path / "old.db"
    with Index(path) as index:
        index.db.execute("ALTER TABLE frames DROP COLUMN caption_ref")
    with Index(path) as index:
        index.add_frame(FrameRecord(frame_id=1, ts=at(0), source="video"), caption_ref=1)
