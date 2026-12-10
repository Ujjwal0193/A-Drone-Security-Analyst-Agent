"""Rule boundaries, alert hygiene and safety conditions, driven through the real engine."""

import re
from datetime import datetime, timedelta

import pytest

from core.engine import Engine
from core.events import TEXT, VIDEO, Observation
from core.rules import load_rules
from core.safety import HUMAN_ACTIONS, is_valid_drone_action
from core.schemas import TelemetryPacket
from core.zones import Line

DAY = datetime(2026, 12, 10, 14, 0, 0)
NIGHT = datetime(2026, 12, 10, 23, 0, 0)
HOME = (20.2596, 84.9012)  # inside the boundary, about 50 m from the dock


def packet(ts, status="flying", battery=90.0, position=HOME, alt=30.0, zone="driveway"):
    return TelemetryPacket(
        ts=ts,
        lat=position[0],
        lon=position[1],
        alt_m=alt,
        heading=90,
        battery=battery,
        camera_zone=zone,
        status=status,
    )


def person(zone="driveway", **kw):
    return Observation(cls="person", zone=zone, **kw)


def truck(zone="main_gate", **kw):
    return Observation(cls="truck", colour="blue", make="ford_f150", zone=zone, **kw)


def watch(engine, start, seconds, observations, step=1, **telemetry):
    for offset in range(0, seconds + 1, step):
        ts = start + timedelta(seconds=offset)
        engine.telemetry(packet(ts, **telemetry))
        engine.frame(offset + 1, ts, observations)
    return engine


def raised(engine, rule_id=None):
    return [a for a in engine.alerts if rule_id in (None, a.rule_id)]


def new_engine(**kw):
    return Engine(load_rules(), config=TEXT, **kw)


def test_the_twelve_builtin_rules_load_with_valid_actions():
    rules = load_rules()
    assert {r.rule_id for r in rules} == {
        "LOITER",
        "NIGHT_PERSON",
        "RESTRICTED_ZONE",
        "REPEAT_VEHICLE",
        "PERIMETER",
        "UNATTENDED_VEHICLE",
        "LOW_BATTERY",
        "RTD_FEASIBILITY",
        "GEOFENCE",
        "ALTITUDE",
        "TELEMETRY_LOST",
        "FEED_LOST",
    }
    for rule in rules:
        assert rule.source == "builtin" and rule.enabled
        template = rule.default_drone_action
        action = template.format(zone="garage", entity="P-001") if template else None
        assert is_valid_drone_action(action), rule.rule_id
        assert rule.default_human_action in HUMAN_ACTIONS, rule.rule_id


# LOITER


@pytest.mark.parametrize(
    "start, seconds, severity", [(DAY, 120, "MED"), (NIGHT, 60, "HIGH")], ids=["day", "night"]
)
def test_loiter_fires_at_the_threshold_and_not_one_second_before(start, seconds, severity):
    assert not raised(watch(new_engine(), start, seconds - 1, [person()]), "LOITER")
    (alert,) = raised(watch(new_engine(), start, seconds, [person()]), "LOITER")
    assert alert.severity == severity
    assert alert.ts == start + timedelta(seconds=seconds)


def test_loiter_raises_once_however_long_they_stay():
    assert len(raised(watch(new_engine(), DAY, 900, [person()]), "LOITER")) == 1


def test_loiter_escalates_instead_of_repeating_when_night_falls():
    engine = watch(new_engine(), datetime(2026, 12, 10, 21, 55), 400, [person()])
    (alert,) = raised(engine, "LOITER")
    assert alert.severity == "HIGH"
    assert alert.ts == datetime(2026, 12, 10, 21, 57)
    assert "Escalated from MED" in alert.reason


def test_changing_zone_restarts_the_dwell():
    engine = watch(new_engine(), DAY, 100, [person(track_id=1)])
    watch(engine, DAY + timedelta(seconds=101), 100, [person("garage", track_id=1)])
    assert not raised(engine, "LOITER")


# NIGHT_PERSON


@pytest.mark.parametrize(
    "clock, fires",
    [("21:59:59", False), ("22:00:00", True), ("04:59:59", True), ("05:00:00", False)],
)
def test_night_window_boundaries(clock, fires):
    start = datetime.fromisoformat(f"2026-12-10T{clock}")
    engine = watch(new_engine(), start, 0, [person()])
    assert bool(raised(engine, "NIGHT_PERSON")) is fires


def test_night_person_actions():
    (alert,) = raised(watch(new_engine(), NIGHT, 4, [person("main_gate")]), "NIGHT_PERSON")
    assert alert.severity == "HIGH"
    assert alert.drone_action == "HOLD_OVER(main_gate) + ZOOM(P-001)"
    assert alert.human_action == "NOTIFY_OWNER"
    assert alert.message == "Person seen at night at main gate, 23:00."
    assert alert.reason and alert.evidence_frames == [1]


def test_a_whitelisted_person_raises_nothing_at_night():
    engine = new_engine(whitelist={"P-001"})
    watch(engine, NIGHT, 90, [person()])
    assert not raised(engine)
    assert engine.entities["P-001"].tag == "whitelisted"


# RESTRICTED_ZONE


def test_walking_into_the_restricted_area_fires():
    engine = watch(new_engine(), DAY, 5, [person(track_id=1)])
    assert not raised(engine)
    watch(engine, DAY + timedelta(seconds=6), 0, [person("restricted_area", track_id=1)])
    (alert,) = raised(engine, "RESTRICTED_ZONE")
    assert alert.drone_action == "TRACK(P-001)" and alert.human_action == "DISPATCH_GUARD"


# REPEAT_VEHICLE


def visits(engine, *hours):
    for hour in hours:
        watch(engine, datetime(2026, 12, 10, 6) + timedelta(hours=hour), 4, [truck()])
    return raised(engine, "REPEAT_VEHICLE")


def test_third_visit_in_a_day_fires():
    assert not visits(new_engine(), 0, 1)
    (alert,) = visits(new_engine(), 0, 1, 2)
    assert alert.severity == "MED" and alert.entity_id == "V-truck-blue-ford_f150"
    assert alert.message == "Blue Ford F150 back for visit 3 at main gate, 08:00."


def test_visits_older_than_24h_do_not_count():
    assert not visits(new_engine(), 0, 20, 25)


def test_a_short_disappearance_is_not_a_new_visit():
    engine = new_engine()
    for minute in (0, 2, 4, 6):
        watch(engine, DAY + timedelta(minutes=minute), 4, [truck()])
    assert not raised(engine, "REPEAT_VEHICLE")
    assert engine.entities["V-truck-blue-ford_f150"].visits == 1


def test_a_whitelisted_vehicle_does_not_fire():
    assert not visits(new_engine(whitelist={"V-truck-blue-ford_f150"}), 0, 1, 2)


# UNATTENDED_VEHICLE


def test_unattended_vehicle_at_the_gate_is_low_then_medium():
    engine = new_engine()
    watch(engine, DAY, 896, [truck()], step=4)
    assert not raised(engine, "UNATTENDED_VEHICLE")
    watch(engine, DAY + timedelta(seconds=900), 0, [truck()])
    assert raised(engine, "UNATTENDED_VEHICLE")[0].severity == "LOW"
    watch(engine, DAY + timedelta(seconds=904), 900, [truck()], step=4)
    (alert,) = raised(engine, "UNATTENDED_VEHICLE")
    assert alert.severity == "MED"


def test_a_vehicle_parked_elsewhere_is_fine():
    engine = watch(new_engine(), DAY, 1000, [truck("parking")], step=4)
    assert not raised(engine)


# PERIMETER


def test_perimeter_fires_on_an_inward_crossing_only():
    line = Line(a=(0, 50), b=(100, 50), inside=(50, 90))

    def walk(ys):
        engine = Engine(load_rules(), config=VIDEO, perimeter=line)
        for second, y in enumerate(ys):
            watch(
                engine,
                DAY + timedelta(seconds=second),
                0,
                [person("perimeter_fence", track_id=1, point=(50, y))],
            )
        return raised(engine, "PERIMETER")

    assert not walk([80, 70, 60, 40, 30])  # leaving
    (alert,) = walk([20, 30, 40, 60, 70])  # arriving
    assert alert.human_action == "DISPATCH_GUARD"


def test_perimeter_fires_when_the_source_reports_a_crossing():
    engine = watch(new_engine(), DAY, 0, [person("perimeter_fence", crossed=True)])
    assert raised(engine, "PERIMETER")


# alert hygiene


def restricted_visit(engine, at_second):
    watch(engine, DAY + timedelta(seconds=at_second), 0, [truck("restricted_area")])


def test_cooldown_suppresses_before_five_minutes_and_not_at_exactly_five():
    engine = new_engine()
    restricted_visit(engine, 0)
    restricted_visit(engine, 299)
    assert len(raised(engine, "RESTRICTED_ZONE")) == 1

    engine = new_engine()
    restricted_visit(engine, 0)
    restricted_visit(engine, 300)
    assert len(raised(engine, "RESTRICTED_ZONE")) == 2


def test_related_alerts_share_an_incident():
    engine = watch(new_engine(), NIGHT, 60, [person("main_gate")])
    night, loiter = raised(engine)
    assert night.incident_id == loiter.incident_id
    watch(engine, NIGHT + timedelta(hours=1), 0, [person("main_gate")])
    assert raised(engine)[-1].incident_id != night.incident_id


def test_alerts_in_different_zones_are_different_incidents():
    engine = watch(new_engine(), NIGHT, 0, [person("main_gate"), person("garage")])
    first, second = raised(engine)
    assert first.incident_id != second.incident_id


def test_a_disabled_rule_stays_quiet():
    rules = [r.model_copy(update={"enabled": r.rule_id != "NIGHT_PERSON"}) for r in load_rules()]
    assert not raised(watch(Engine(rules, config=TEXT), NIGHT, 4, [person()]))


# safety rules


def fly(engine, packets):
    for i, p in enumerate(packets, start=1):
        engine.telemetry(p)
        engine.frame(i, p.ts, [])
    return engine


@pytest.mark.parametrize("battery, fires", [(20.5, False), (20.0, True)])
def test_low_battery_boundary(battery, fires):
    engine = fly(new_engine(), [packet(DAY, battery=battery)])
    assert bool(raised(engine, "LOW_BATTERY")) is fires


def test_a_charging_drone_with_a_low_battery_is_not_an_alert():
    assert not raised(fly(new_engine(), [packet(DAY, status="charging", battery=5)]))


def test_return_feasibility_depends_on_the_distance_to_the_dock():
    far = (20.2611, 84.9023)  # about 180 m: 36 s of flight at 5 m/s = 1.8% + 10% margin
    near = (20.2600, 84.9010)  # on the dock: only the margin
    assert raised(fly(new_engine(), [packet(DAY, battery=11, position=far)]), "RTD_FEASIBILITY")
    engine = fly(new_engine(), [packet(DAY, battery=11, position=near)])
    assert not raised(engine, "RTD_FEASIBILITY")
    (alert,) = raised(fly(new_engine(), [packet(DAY, battery=9, position=near)]), "RTD_FEASIBILITY")
    assert alert.severity == "CRITICAL" and alert.drone_action == "RETURN_TO_DOCK"


def test_geofence_breach():
    engine = fly(new_engine(), [packet(DAY, position=(20.2625, 84.9012))])
    (alert,) = raised(engine, "GEOFENCE")
    assert (alert.drone_action, alert.human_action) == ("RETURN_TO_DOCK", "NOTIFY_OPERATOR")


@pytest.mark.parametrize("alt, fires", [(9.9, True), (10, False), (60, False), (60.1, True)])
def test_altitude_band(alt, fires):
    engine = fly(new_engine(), [packet(DAY, alt=alt)])
    assert bool(raised(engine, "ALTITUDE")) is fires


@pytest.mark.parametrize("gap, fires", [(4, False), (5, True)])
def test_telemetry_lost_boundary(gap, fires):
    engine = fly(new_engine(), [packet(DAY)])
    engine.tick(DAY + timedelta(seconds=gap))
    assert bool(raised(engine, "TELEMETRY_LOST")) is fires


def test_telemetry_silence_while_docked_is_normal():
    engine = fly(new_engine(), [packet(DAY, status="charging")])
    engine.tick(DAY + timedelta(minutes=10))
    assert not raised(engine)


@pytest.mark.parametrize("gap, fires", [(4, False), (5, True)])
def test_feed_lost_boundary(gap, fires):
    engine = fly(new_engine(), [packet(DAY)])
    for second in range(1, gap + 1):
        engine.telemetry(packet(DAY + timedelta(seconds=second)))
    assert bool(raised(engine, "FEED_LOST")) is fires


def test_a_new_flight_does_not_inherit_the_old_feed_gap():
    engine = fly(new_engine(), [packet(DAY), packet(DAY + timedelta(seconds=1), status="rtd")])
    fly(engine, [packet(DAY + timedelta(hours=1))])
    assert not raised(engine)


def test_out_of_order_telemetry_is_ignored():
    engine = fly(new_engine(), [packet(DAY + timedelta(seconds=10))])
    engine.telemetry(packet(DAY, battery=5))
    assert not raised(engine)


def test_a_persisting_safety_condition_raises_once():
    engine = watch(new_engine(), DAY, 600, [], battery=15)
    assert len(raised(engine, "LOW_BATTERY")) == 1


# safety over security


def test_an_open_hold_is_cancelled_when_the_battery_drops_later():
    engine = watch(new_engine(), NIGHT, 4, [person()])
    assert raised(engine, "NIGHT_PERSON")[0].drone_action.startswith("HOLD_OVER")
    watch(engine, NIGHT + timedelta(seconds=5), 0, [person()], battery=18)
    (alert,) = raised(engine, "NIGHT_PERSON")
    assert alert.drone_action == "RETURN_TO_DOCK"
    assert alert.human_action == "DISPATCH_GUARD"
    assert alert.overridden_by_safety


def test_a_new_alert_during_low_battery_is_overridden():
    engine = watch(new_engine(), DAY, 0, [person("restricted_area")], battery=18)
    (alert,) = raised(engine, "RESTRICTED_ZONE")
    assert alert.drone_action == "RETURN_TO_DOCK" and alert.overridden_by_safety


def test_every_alert_has_a_reason_actions_and_a_brief_style_line():
    engine = watch(new_engine(), NIGHT, 130, [person("restricted_area")], battery=15)
    assert len(raised(engine)) >= 4
    for alert in raised(engine):
        assert re.fullmatch(r"[A-Z].+ at [a-z ]+, \d\d:\d\d\.", alert.message), alert.message
        assert alert.reason and alert.human_action in HUMAN_ACTIONS
        assert is_valid_drone_action(alert.drone_action)
        assert alert.incident_id


def test_a_later_flight_does_not_rewrite_an_old_alert():
    engine = watch(new_engine(), DAY, 4, [truck("restricted_area")])
    watch(engine, DAY + timedelta(hours=1), 4, [truck("restricted_area")], battery=15)
    first, second = raised(engine, "RESTRICTED_ZONE")
    assert not first.overridden_by_safety and first.drone_action.startswith("TRACK")
    assert second.overridden_by_safety and second.drone_action == "RETURN_TO_DOCK"


def test_an_alert_records_when_it_was_raised_not_only_when_the_subject_was_first_seen():
    # VIDEO confirms a track after 3 frames: the event is dated to the first sighting
    engine = watch(Engine(load_rules(), config=VIDEO), DAY, 2, [person("restricted_area")])
    (alert,) = raised(engine, "RESTRICTED_ZONE")
    assert alert.ts == DAY
    assert alert.raised_at == DAY + timedelta(seconds=2)


def test_a_safety_alert_is_raised_when_it_happens():
    engine = watch(new_engine(), DAY, 0, [], battery=15)
    (alert,) = raised(engine, "LOW_BATTERY")
    assert alert.raised_at == alert.ts == DAY
