from datetime import datetime

import pytest
from pydantic import ValidationError

from core import schemas as s

CONTRACT_FIELDS = {
    s.TelemetryPacket: "ts lat lon alt_m heading battery camera_zone status",
    s.FrameRecord: "frame_id ts source segment_id camera_zone caption thumb_path "
    "telemetry_ref telemetry_stale",
    s.Detection: "frame_id cls conf bbox track_id object_zone colour crop_path",
    s.Entity: "entity_id cls attributes emb first_seen last_seen visits tag",
    s.Event: "event_id ts type entity_id track_id zone frame_id attributes dwell_s",
    s.Rule: "rule_id name source classes zones time_window min_dwell_s min_visits "
    "exclude_whitelisted severity default_drone_action default_human_action enabled "
    "category params",
    s.Alert: "alert_id ts rule_id severity entity_id zone reason drone_action human_action "
    "evidence_frames status source overridden_by_safety message incident_id raised_at",
}


@pytest.mark.parametrize("model", CONTRACT_FIELDS, ids=lambda m: m.__name__)
def test_field_names_match_plan_contract(model):
    assert set(model.model_fields) == set(CONTRACT_FIELDS[model].split())


def packet(**over):
    base = dict(
        ts="2026-12-10T23:58:00",
        lat=20.2601,
        lon=84.9012,
        alt_m=30,
        camera_zone="main_gate",
        battery=64,
        heading=90,
        status="flying",
    )
    return s.TelemetryPacket(**(base | over))


def test_plan_example_packet_parses():
    assert packet().ts == datetime(2026, 12, 10, 23, 58)


@pytest.mark.parametrize(
    "over",
    [{"battery": 101}, {"battery": -1}, {"status": "hovering"}, {"lat": 91}, {"lon": 181}],
)
def test_invalid_telemetry_is_rejected(over):
    with pytest.raises(ValidationError):
        packet(**over)


def test_aware_timestamp_becomes_naive_property_time():
    assert packet(ts="2026-12-10T18:30:00+00:00").ts == datetime(2026, 12, 11, 0, 0)


def test_text_frame_input_matches_scenario_line():
    f = s.TextFrame(frame_id=1, ts="2026-12-10T23:58:00", desc="blue Ford F150 at main gate")
    assert f.desc.startswith("blue")


def test_unknown_severity_is_rejected():
    with pytest.raises(ValidationError):
        s.ExpectedAlert(
            rule_id="LOITER", severity="SEVERE", ts="2026-12-10T00:00:00", drone_action=None
        )
