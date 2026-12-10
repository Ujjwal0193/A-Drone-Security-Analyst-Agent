import sqlite3
from datetime import datetime, timedelta

import pytest

from core.index import Index
from core.schemas import Alert, Detection, Entity, Event, FrameRecord

T = datetime(2026, 12, 10, 12, 0, 0)


def minute(n):
    return T + timedelta(minutes=n)


def frame(fid, at, caption, camera_zone="main_gate"):
    return FrameRecord(
        frame_id=fid, ts=minute(at), source="text", caption=caption, camera_zone=camera_zone
    )


@pytest.fixture
def index(tmp_path):
    with Index(tmp_path / "t.db") as ix:
        # inserted out of time order on purpose
        ix.add_frame(frame(3, 30, "F-150 reversing", "parking"), alt_m=30, battery=80)
        ix.add_frame(frame(1, 10, "blue truck at main gate"))
        ix.add_frame(frame(2, 20, "red pickup in the driveway"))
        ix.add_frame(frame(4, 40, "man walking", "garage"))
        ix.add_frame(frame(5, 50, "quiet gate"))
        for fid, cls, zone in [
            (1, "truck", "main_gate"),
            (2, "truck", "driveway"),
            (3, "truck", None),
            (4, "person", None),
        ]:
            ix.add_detection(
                Detection(frame_id=fid, cls=cls, conf=1.0, object_zone=zone),
                entity_id=f"{cls}-{fid}",
            )
        yield ix


def ids(rows):
    return [r["frame_id"] for r in rows]


@pytest.mark.parametrize("query", ["truck", "pickup", "F150", "Show all truck events"])
def test_search_finds_every_truck_alias_in_time_order(index, query):
    assert ids(index.search(query)) == [1, 2, 3]


def test_search_combines_words_and_time(index):
    assert ids(index.search("blue truck")) == [1]
    assert ids(index.search("truck", start=minute(15), end=minute(25))) == [2]


@pytest.mark.parametrize("query", ["", "   ", "zebra", 'truck" OR (', "NEAR AND *"])
def test_search_survives_odd_input(index, query):
    assert isinstance(index.search(query), list)


def test_time_range_is_inclusive_and_ordered(index):
    assert ids(index.query_frames(start=minute(20), end=minute(40))) == [2, 3, 4]
    assert ids(index.query_frames(start="2026-12-10T12:45:00")) == [5]


def test_query_by_class_accepts_aliases(index):
    assert ids(index.query_frames(cls="pickup")) == [1, 2, 3]
    assert ids(index.query_frames(cls="man")) == [4]
    assert index.query_frames(cls="giraffe") == []


def test_zone_uses_object_zone_then_camera_zone(index):
    assert ids(index.query_frames(zone="driveway")) == [2]  # object zone beats camera zone
    assert ids(index.query_frames(zone="parking")) == [3]  # falls back to camera zone
    assert ids(index.query_frames(zone="main_gate")) == [1, 5]  # 5 has no detections
    assert index.query_frames(cls="person", zone="main_gate") == []


def test_query_by_entity(index):
    assert ids(index.query_frames(entity_id="truck-2")) == [2]


def test_events_round_trip_and_filter(index):
    index.add_entity(Entity(entity_id="E1", cls="truck", first_seen=T, last_seen=T))
    entered = Event(
        event_id="ev1",
        ts=minute(10),
        type="ENTERED",
        entity_id="E1",
        track_id=4,
        zone="main_gate",
        frame_id=1,
    )
    walked = Event(
        event_id="ev2",
        ts=minute(40),
        type="ENTERED",
        zone="garage",
        attributes={"cls": "person"},
        dwell_s=12.5,
    )
    index.add_event(walked)
    index.add_event(entered)
    assert index.query_events() == [entered, walked]
    assert index.query_events(cls="pickup") == [entered]
    assert index.query_events(cls="person") == [walked]
    assert index.query_events(zone="garage", start=minute(30)) == [walked]
    assert index.query_events(entity_id="E1") == [entered]


def test_entity_and_alert_updates_replace_the_row(index):
    entity = Entity(
        entity_id="E1",
        cls="car",
        first_seen=T,
        last_seen=T,
        emb=[0.5, -1.0],
        attributes={"colour": "blue"},
    )
    index.add_entity(entity)
    index.add_entity(entity.model_copy(update={"visits": 3}))
    got = index.get_entity("E1")
    assert (got.visits, got.attributes, got.emb) == (3, {"colour": "blue"}, [0.5, -1.0])
    assert index.get_entity("nope") is None

    alert = Alert(alert_id="a1", ts=T, rule_id="LOITER", severity="MED", evidence_frames=[1, 2])
    index.add_alert(alert)
    index.add_alert(alert.model_copy(update={"severity": "HIGH"}))
    assert [(a.severity, a.evidence_frames) for a in index.query_alerts()] == [("HIGH", [1, 2])]


def test_data_persists_and_clear_empties_it(tmp_path):
    path = tmp_path / "p.db"
    with Index(path) as ix:
        ix.add_frame(frame(1, 0, "blue truck"))
    with Index(path) as ix:
        assert ids(ix.search("truck")) == [1]
        ix.clear()
        assert ix.search("truck") == [] and ix.query_frames() == []
        ix.add_frame(frame(1, 0, "white car"))
        assert ids(ix.search("car")) == [1]


def test_a_database_from_before_the_alert_columns_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE alerts(alert_id TEXT PRIMARY KEY, ts TEXT, rule_id TEXT, severity TEXT, "
        "entity_id TEXT, zone TEXT, reason TEXT, drone_action TEXT, human_action TEXT, "
        "evidence TEXT, status TEXT, source TEXT, overridden_by_safety INT)"
    )
    old.commit()
    old.close()
    alert = Alert(
        alert_id="a1", ts=T, rule_id="LOITER", severity="MED", message="m", incident_id="I-001"
    )
    with Index(path) as index:
        index.add_alert(alert)
        assert index.query_alerts() == [alert]


def test_the_raise_time_of_an_alert_is_stored(index):
    alert = Alert(alert_id="a9", ts=T, rule_id="LOITER", severity="MED", raised_at=minute(2))
    index.add_alert(alert)
    (got,) = index.query_alerts()
    assert got.raised_at == minute(2)


def test_search_with_fts_syntax_does_not_raise(index):
    assert isinstance(index.search('blue "car* AND -'), list)
    assert isinstance(index.search("NEAR( OR ) ^"), list)
