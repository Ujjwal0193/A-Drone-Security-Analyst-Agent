from datetime import datetime, timedelta

import pytest

from sim.telemetry_gen import (
    BatteryDrop,
    Dropout,
    GeofenceDrift,
    Window,
    generate_telemetry,
    load_property_map,
)

T = datetime(2026, 12, 10, 12, 0, 0)


def sec(n):
    return T + timedelta(seconds=n)


def inside_boundary(p):
    lats = [lat for lat, _ in load_property_map()["boundary"]]
    lons = [lon for _, lon in load_property_map()["boundary"]]
    return min(lats) <= p.lat <= max(lats) and min(lons) <= p.lon <= max(lons)


WINDOWS = [Window(sec(0), sec(60), "main_gate"), Window(sec(3600), sec(3660), "garage")]


def at(packets, n):
    return next(p for p in packets if p.ts == sec(n))


def test_same_seed_same_output_and_other_seed_differs():
    assert generate_telemetry(WINDOWS, seed=7) == generate_telemetry(WINDOWS, seed=7)
    assert generate_telemetry(WINDOWS, seed=7) != generate_telemetry(WINDOWS, seed=8)


def test_timestamps_strictly_increase_and_battery_in_range():
    packets = generate_telemetry(WINDOWS, start_battery=3)
    assert all(a.ts < b.ts for a, b in zip(packets, packets[1:], strict=False))
    assert all(0 <= p.battery <= 100 for p in packets)


def test_mission_order():
    packets = generate_telemetry(WINDOWS[:1])
    statuses = [p.status for p in packets]
    order = [s for i, s in enumerate(statuses) if i == 0 or s != statuses[i - 1]]
    assert order == ["docked", "launching", "flying", "rtd", "charging"]


def test_hover_is_one_hertz_at_the_requested_zone():
    packets = generate_telemetry(WINDOWS)
    for window in WINDOWS:
        hover = [p for p in packets if window.start <= p.ts <= window.end]
        assert len(hover) == 61
        assert {(p.status, p.camera_zone) for p in hover} == {("flying", window.camera_zone)}
        assert all(inside_boundary(p) for p in hover)


def test_battery_drains_in_flight_and_recharges_at_dock():
    packets = generate_telemetry(WINDOWS)
    assert at(packets, 60).battery < at(packets, 0).battery
    assert at(packets, 3570).battery > at(packets, 90).battery


def test_dropout_removes_packets():
    packets = generate_telemetry(WINDOWS[:1], dropouts=[Dropout(sec(20), sec(40))])
    times = {p.ts for p in packets}
    assert sec(19) in times and sec(40) in times
    assert not any(sec(20) <= t < sec(40) for t in times)


def test_battery_drop_sets_level_then_keeps_draining():
    packets = generate_telemetry(WINDOWS[:1], battery_drops=[BatteryDrop(sec(8), 18)])
    assert at(packets, 7).battery > 90
    assert at(packets, 8).battery == pytest.approx(18)
    assert at(packets, 40).battery < 18


def test_geofence_drift_leaves_the_boundary_only_inside_the_fault():
    packets = generate_telemetry(WINDOWS[:1], drifts=[GeofenceDrift(sec(20), sec(30))])
    assert not inside_boundary(at(packets, 20))
    assert inside_boundary(at(packets, 19))
    assert inside_boundary(at(packets, 30))


def test_unknown_zone_and_overlapping_windows_are_rejected():
    with pytest.raises(ValueError):
        generate_telemetry([Window(sec(0), sec(60), "swimming_pool")])
    with pytest.raises(ValueError):
        generate_telemetry([Window(sec(0), sec(60), "garage"), Window(sec(70), sec(90), "garage")])


def test_every_parser_zone_is_on_the_property_map():
    from core.aliases import ZONES

    assert set(ZONES) <= set(load_property_map()["zones"])
