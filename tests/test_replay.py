"""Replay helpers for the live monitor: the compressed clock, incidents and safety overrides."""

from datetime import datetime

from app import replay
from core.schemas import Alert, TelemetryPacket
from core.zones import load_property_map

D = datetime(2026, 12, 10)


def at(h, m, s=0):
    return D.replace(hour=h, minute=m, second=s)


SEGMENTS = [
    {
        "segment_id": "s8",
        "start": "2026-12-10T16:40:00",
        "end": "2026-12-10T16:40:59",
        "label": "Late afternoon",
        "clip": "clips_annotated/s8.mp4",
    },
    {
        "segment_id": "s1",
        "start": "2026-12-10T08:12:00",
        "end": "2026-12-10T08:12:20",
        "label": "Morning",
        "clip": "clips_annotated/s1.mp4",
    },
]
SPANS = replay.spans(SEGMENTS)


def stairs(entity, seen, raised=None, overridden=False, incident="I-002"):
    return Alert(
        alert_id=f"AL-{entity}",
        ts=seen,
        raised_at=raised or seen,
        rule_id="RESTRICTED_ZONE",
        severity="HIGH",
        entity_id=entity,
        zone="restricted_area",
        drone_action="RETURN_TO_DOCK" if overridden else f"TRACK({entity})",
        human_action="DISPATCH_GUARD",
        overridden_by_safety=overridden,
        incident_id=incident,
    )


BATTERY = Alert(
    alert_id="AL-B",
    ts=at(16, 40, 30),
    raised_at=at(16, 40, 30),
    rule_id="LOW_BATTERY",
    severity="HIGH",
    drone_action="RETURN_TO_DOCK",
    incident_id="I-003",
)


def test_spans_are_sorted_by_start():
    assert [s.segment_id for s in SPANS] == ["s1", "s8"]


def test_total_seconds_skips_gaps():
    assert replay.total_seconds(SPANS) == 20 + 59


def test_playhead_maps_into_the_second_segment():
    span, ts = replay.at_playhead(SPANS, 25)
    assert span.segment_id == "s8" and ts == at(16, 40, 5)


def test_playhead_past_the_end_clamps_to_the_last_second():
    assert replay.at_playhead(SPANS, 10_000)[1] == at(16, 40, 59)
    assert replay.at_playhead(SPANS, -5)[1] == at(8, 12)


def test_playhead_of_is_the_inverse_and_gaps_go_forward():
    assert replay.playhead_of(SPANS, at(16, 40, 5)) == 25
    assert replay.playhead_of(SPANS, at(12, 0)) == 20


def test_override_badge_appears_only_from_the_drop():
    alert = stairs("P-044", at(16, 40, 8), overridden=True)
    alerts = [alert, BATTERY]
    assert replay.override_at(alert, alerts) == at(16, 40, 30)
    before = replay.as_of(alert, alerts, at(16, 40, 20))
    assert not before.overridden_by_safety and before.drone_action == "TRACK(P-044)"
    assert replay.as_of(alert, alerts, at(16, 40, 31)) == alert


def test_an_alert_raised_during_low_battery_is_overridden_at_once():
    alert = stairs("P-083", at(16, 40, 31), raised=at(16, 40, 32), overridden=True)
    assert replay.override_at(alert, [alert, BATTERY]) == at(16, 40, 32)


def test_an_alert_that_was_never_overridden_has_no_override_time():
    alert = stairs("P-022", at(16, 40))
    assert replay.override_at(alert, [alert, BATTERY]) is None


def test_incidents_group_by_id_newest_first_with_the_highest_severity():
    low = stairs("P-1", at(16, 40), incident="I-002").model_copy(update={"severity": "MED"})
    high = stairs("P-2", at(16, 40, 9), incident="I-002")
    found = replay.incidents([low, high, BATTERY])
    assert [i.incident_id for i in found] == ["I-003", "I-002"]
    stairs_incident = found[1]
    assert stairs_incident.severity == "HIGH" and len(stairs_incident.alerts) == 2
    assert (stairs_incident.first, stairs_incident.last) == (at(16, 40), at(16, 40, 9))


def test_dock_distance_is_zero_at_the_dock():
    lat, lon = load_property_map()["dock"]
    packet = TelemetryPacket(
        ts=at(8, 0),
        lat=lat,
        lon=lon,
        alt_m=0,
        heading=0,
        battery=100,
        camera_zone="driveway",
        status="docked",
    )
    assert replay.dock_distance_m(packet) < 0.5


def test_before_the_override_the_reason_has_no_override_note():
    alert = stairs("P-044", at(16, 40, 8), overridden=True).model_copy(
        update={
            "reason": "Arrived in restricted_area; not whitelisted. Safety override "
            "(LOW_BATTERY): TRACK(P-044) replaced with RETURN_TO_DOCK."
        }
    )
    before = replay.as_of(alert, [alert, BATTERY], at(16, 40, 20))
    assert before.reason == "Arrived in restricted_area; not whitelisted."
