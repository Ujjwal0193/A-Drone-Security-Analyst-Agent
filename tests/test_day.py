"""Tracks -> events, entities and the property database (plan §5.0)."""

from datetime import date, datetime, time

from core.index import Index
from core.manifest import DayManifest, Segment, scene_name
from core.zones import ClipZones
from perception import day as day_builder
from perception.tracks import Det, build_tracks

DRIVE = ClipZones({"driveway": [(0, 400), (1000, 400), (1000, 700), (0, 700)]})
SIZE = (1000, 700)


def segment(sid, start, **kw):
    return Segment(
        id=sid,
        clip="clips_raw/a.mp4",
        clip_start_s=0,
        clip_end_s=4,
        property_start=start,
        camera_zone="parking",
        **kw,
    )


DAY = DayManifest(
    property_tz="Asia/Kolkata",
    date=date(2026, 12, 10),
    segments=[segment("s1", time(8, 12)), segment("s9", time(17, 20), replay_of="s1")],
)


def moving_car():
    return [
        Det(t / 5, 1, "car", 0.9, (50 + 30 * t, 450, 250 + 30 * t, 560), 40.0) for t in range(20)
    ]


def segment_data(entity="V-001", continuing=False):
    samples = [t / 5 for t in range(20)]
    return [
        day_builder.SegmentData(
            segment=s,
            frame_size=SIZE,
            samples=samples,
            tracks=build_tracks(moving_car(), SIZE),
            zones=DRIVE,
            vehicles={1: day_builder.Seen(entity, "blue", continuing and s.id == "s9")},
        )
        for s in DAY.segments
    ]


def simulate():
    return day_builder.simulate(DAY, segment_data())


def test_the_replayed_vehicle_has_two_visits_and_never_a_made_up_exit():
    result = simulate()
    assert result.engine.entities["V-001"].visits == 2
    assert [e.type for e in result.engine.events] == ["ENTERED", "ENTERED"]
    assert result.engine.alerts == []


def test_zones_come_from_the_polygon_not_the_camera():
    assert {e.zone for e in simulate().engine.events} == {"driveway"}


def test_one_frame_a_second_is_indexed_plus_every_evidence_frame():
    result = simulate()
    first = [result.frames[i] for i in result.indexed if result.frames[i].segment == "s1"]
    assert [round(f.t, 1) for f in first] == [0.0, 1.0, 2.0, 3.0]
    assert {e.frame_id for e in result.engine.events} <= set(result.indexed)
    assert len(result.frames) == 40 and len({f.frame_id for f in result.frames.values()}) == 40


def test_frames_carry_property_time_inside_the_segment_window():
    result = simulate()
    for frame in result.frames.values():
        start = datetime.combine(
            DAY.date, next(s.property_start for s in DAY.segments if s.id == frame.segment)
        )
        assert 0 <= (frame.ts - start).total_seconds() < 4


def test_people_get_their_own_id_for_each_track():
    walker = [Det(t / 5, 7, "person", 0.9, (600, 450, 640, 560), 10.0) for t in range(20)]
    data = segment_data()
    for item in data:
        item.tracks = build_tracks(walker, SIZE)
    ids = [e.entity_id for e in day_builder.simulate(DAY, data).engine.events]
    assert ids == ["P-001", "P-002"]


def test_captions_follow_the_heartbeat_new_arrivals_and_spacing():
    frames = [(i, float(i)) for i in range(20)]
    chosen = day_builder.choose_captions(frames, arrivals={1, 8, 9}, required={17})
    # first frame, heartbeat every 5 s, a new arrival if 3 s have passed, required frames
    assert chosen == [0, 5, 8, 13, 17]


def test_every_other_frame_links_to_the_caption_before_it():
    refs = day_builder.link_captions([0, 1, 2, 3, 4], captioned={0, 3})
    assert refs == {1: 0, 2: 0, 4: 3}


def test_the_database_holds_frames_detections_segments_and_replay_note(tmp_path):
    result = simulate()
    first = result.indexed[0]
    day_builder.write_db(
        tmp_path / "p.db",
        DAY,
        result,
        captions={first: "A blue car drives along the driveway."},
        refs={i: first for i in result.indexed[1:]},
        thumbs={i: f"thumbs/{i}.jpg" for i in result.indexed},
        clips={"s1": "clips_annotated/s1.mp4", "s9": "clips_annotated/s9.mp4"},
    )
    with Index(tmp_path / "p.db") as index:
        frames = index.query_frames()
        assert [f["frame_id"] for f in frames] == result.indexed
        assert all(f["source"] == "video" and f["thumb"] for f in frames)
        assert index.query_frames(entity_id="V-001")
        assert index.get_entity("V-001").visits == 2
        replay = index.segments()[1]
        assert (replay["replay_of"], replay["clip"]) == ("s1", "clips_annotated/s9.mp4")
        assert index.telemetry_at("2026-12-10T08:12:02").status == "flying"


def test_a_segment_without_a_scene_is_its_own_clip():
    assert scene_name(DAY.segments[0]) == "a"
    assert scene_name(segment("s3", time(10), scene="carpark")) == "carpark"


def test_parked_vehicles_are_logged_as_parked_not_as_arrivals():
    parked = [Det(t / 5, 1, "car", 0.9, (50, 450, 250, 560), 40.0) for t in range(20)]
    data = segment_data()
    data[0].tracks = build_tracks(parked, SIZE)
    first, second = day_builder.simulate(DAY, data).engine.events
    assert first.attributes["parked"] and first.attributes["log"] == (
        "Blue car parked at driveway, 08:12."
    )
    assert "parked" not in second.attributes
    assert second.attributes["log"] == "Blue car spotted at driveway, 17:20."
