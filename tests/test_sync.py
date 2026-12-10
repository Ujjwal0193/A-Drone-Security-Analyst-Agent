from datetime import datetime, timedelta

from core.schemas import TelemetryPacket
from core.sync import match_telemetry

T0 = datetime(2026, 12, 10, 12, 0, 0)


def pkt(offset):
    return TelemetryPacket(
        ts=T0 + timedelta(seconds=offset),
        lat=20.0,
        lon=84.0,
        alt_m=30,
        heading=0,
        battery=80,
        camera_zone="parking",
        status="flying",
    )


def test_nearest_packet_within_tolerance():
    packet, stale = match_telemetry(T0 + timedelta(seconds=10.8), [pkt(10), pkt(11), pkt(12)])
    assert packet.ts == T0 + timedelta(seconds=11)
    assert stale is False


def test_gap_carries_last_known_value_and_marks_stale():
    packet, stale = match_telemetry(T0 + timedelta(seconds=30), [pkt(10), pkt(60)])
    assert packet.ts == T0 + timedelta(seconds=10)
    assert stale is True


def test_frame_before_any_packet_has_no_telemetry():
    assert match_telemetry(T0, [pkt(10)]) == (None, True)


def test_no_telemetry_at_all():
    assert match_telemetry(T0, []) == (None, True)
