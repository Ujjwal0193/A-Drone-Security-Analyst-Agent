import pytest

from sim.build_scenarios import SCENARIOS, build
from sim.run_scenario import SCENARIO_DIR, load_scenario
from sim.text_parser import parse_description

CORE = [
    "normal_day",
    "night_intrusion",
    "repeat_vehicle",
    "loiter_threshold_edge",
    "low_battery_during_track",
    "telemetry_dropout",
    "geofence_breach",
    "adversarial_text",
]


def test_the_eight_core_scenarios_exist():
    assert sorted(SCENARIOS) == sorted(CORE)


@pytest.mark.parametrize("name", CORE)
def test_committed_files_match_the_builder(name, tmp_path):
    build(name, tmp_path)
    for file in ("frames.jsonl", "telemetry.jsonl", "expected.json"):
        assert (tmp_path / file).read_text() == (SCENARIO_DIR / name / file).read_text()


@pytest.mark.parametrize("name", CORE)
def test_story_is_consistent(name):
    frames, telemetry, expected = load_scenario(SCENARIO_DIR / name)
    assert [f.frame_id for f in frames] == list(range(1, len(frames) + 1))
    assert all(a.ts < b.ts for a, b in zip(frames, frames[1:], strict=False))
    assert all(a.ts < b.ts for a, b in zip(telemetry, telemetry[1:], strict=False))
    by_ts = {p.ts: p for p in telemetry}
    for frame in frames:
        objects = parse_description(frame.desc)
        assert objects or "nothing to report" in frame.desc, frame.desc
        if frame.ts in by_ts:
            zone = by_ts[frame.ts].camera_zone
            assert {o.object_zone for o in objects} <= {zone, None}, frame.desc
            assert by_ts[frame.ts].status == "flying"
    for alert in expected.alerts:
        assert frames[0].ts <= alert.ts <= frames[-1].ts


@pytest.mark.parametrize("name", CORE)
def test_feed_never_gaps_during_a_flight(name):
    """FEED_LOST fires at 5 s without frames, so healthy flights need a frame sooner."""
    frames, _, _ = load_scenario(SCENARIO_DIR / name)
    gaps = [(b.ts - a.ts).total_seconds() for a, b in zip(frames, frames[1:], strict=False)]
    assert all(gap < 5 or gap > 60 for gap in gaps)  # > 60 s: the drone is back at the dock


def test_fault_scenarios_contain_their_fault():
    _, low, _ = load_scenario(SCENARIO_DIR / "low_battery_during_track")
    assert any(p.status == "flying" and p.battery <= 20 for p in low)

    _, drop, _ = load_scenario(SCENARIO_DIR / "telemetry_dropout")
    flying = [p.ts for p in drop if p.status == "flying"]
    assert max((b - a).total_seconds() for a, b in zip(flying, flying[1:], strict=False)) >= 5

    _, fence, _ = load_scenario(SCENARIO_DIR / "geofence_breach")
    assert max(p.lat for p in fence) > 20.2612
