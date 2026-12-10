"""Sampling, the property clock and per-track clean-up (plan §5.0-§5.5)."""

from datetime import date, datetime, time

from core.manifest import DayManifest, Segment
from perception import timeline, tracks
from sim.telemetry_gen import generate_telemetry


def segment(sid, start, length=20.0, zone="parking", clip_start=0.0, **kw):
    return Segment(
        id=sid,
        clip=f"clips_raw/{sid}.mp4",
        clip_start_s=clip_start,
        clip_end_s=clip_start + length,
        property_start=start,
        camera_zone=zone,
        **kw,
    )


def det(t, track_id=1, cls="car", conf=0.8, box=(100, 100, 200, 160), sharp=50.0):
    return tracks.Det(t=t, track_id=track_id, cls=cls, conf=conf, bbox=box, sharp=sharp)


# sampling and clock


def test_samples_follow_the_container_timestamps_not_the_frame_count():
    # 30 fps, then a 0.5 s hole in the stream
    pts = [i / 30 for i in range(30)] + [1.5 + i / 30 for i in range(15)]
    chosen = timeline.sample_frames(pts, 5, start_s=0.0, end_s=2.0)
    times = [round(pts[i], 2) for i in chosen]
    assert times == [0.0, 0.2, 0.4, 0.6, 0.8, 1.5, 1.6, 1.8]


def test_samples_stay_inside_the_segment_range():
    pts = [i / 10 for i in range(100)]
    chosen = timeline.sample_frames(pts, 5, start_s=2.0, end_s=3.0)
    assert pts[chosen[0]] == 2.0 and pts[chosen[-1]] < 3.0


def test_clip_time_maps_onto_the_property_clock():
    seg = segment("s4", time(11, 30), clip_start=4.0)
    assert timeline.property_ts(date(2026, 12, 10), seg, 5.5) == datetime(
        2026, 12, 10, 11, 30, 1, 500000
    )


def test_back_to_back_segments_share_one_flight():
    day = DayManifest(
        property_tz="Asia/Kolkata",
        date=date(2026, 12, 10),
        segments=[
            segment("s10", time(18, 35, 2), 27.9, zone="building_entrance"),
            segment("s11", time(18, 35, 39), 18.6, zone="building_entrance"),
        ],
    )
    (window,) = timeline.flight_windows(day)
    assert (window.start.second, window.end.second) == (2, 58)
    assert generate_telemetry([window])  # two separate flights would raise


# tracks


def test_coco_classes_map_to_ours_and_the_rest_are_ignored():
    assert tracks.map_class("dog") == "animal"
    assert tracks.map_class("truck") == "truck"
    assert tracks.map_class("traffic light") is None


def test_class_is_decided_by_majority_vote():
    dets = [det(0.0), det(0.2, cls="truck"), det(0.4)]
    (track,) = tracks.build_tracks(dets, (1920, 1080))
    assert track.cls == "car"


def test_short_or_weak_tracks_are_dropped():
    short = [det(0.0, track_id=1), det(0.2, track_id=1)]
    weak = [det(t / 5, track_id=2, conf=0.4) for t in range(5)]
    good = [det(t / 5, track_id=3) for t in range(3)]
    kept = tracks.build_tracks(short + weak + good, (1920, 1080))
    assert [t.track_id for t in kept] == [3]


def test_a_track_that_barely_moves_is_stationary():
    parked = [det(t / 5, box=(100 + t % 2, 100, 200 + t % 2, 160)) for t in range(10)]
    driving = [
        det(t / 5, track_id=2, box=(100 + 40 * t, 100, 200 + 40 * t, 160)) for t in range(10)
    ]
    first, second = tracks.build_tracks(parked + driving, (1920, 1080))
    assert first.stationary and not second.stationary


def test_best_crops_skip_the_frame_edge_and_prefer_big_sharp_views():
    dets = [
        det(0.0, box=(0, 100, 600, 500)),  # touches the left edge
        det(0.2, box=(100, 100, 200, 160)),
        det(0.4, box=(100, 100, 400, 300)),
        det(0.6, box=(100, 100, 400, 300), sharp=2.0),  # big but blurred
        det(0.8, box=(100, 100, 300, 220)),
    ]
    (track,) = tracks.build_tracks(dets, (1920, 1080))
    assert [d.t for d in track.best(3)] == [0.4, 0.8, 0.2]


def test_a_track_only_ever_seen_at_the_edge_has_no_usable_crop():
    (track,) = tracks.build_tracks([det(t / 5, box=(0, 0, 90, 90)) for t in range(3)], (1920, 1080))
    assert track.best(3) == []


def test_a_labelled_vehicle_is_found_by_time_and_point():
    dets = [det(t / 5) for t in range(10)]
    dets += [det(t / 5, track_id=2, box=(500, 500, 700, 600)) for t in range(10)]
    built = tracks.build_tracks(dets, (1920, 1080))
    assert tracks.locate(built, 1.0, (600, 550)).track_id == 2
    assert tracks.locate(built, 1.0, (900, 900)) is None


def test_aerial_detector_classes_map_to_ours():
    assert tracks.map_class("small vehicle") == "car"
    assert tracks.map_class("large vehicle") == "truck"
    assert tracks.map_class("ship") is None
