"""End to end: scenario -> events -> alerts -> DB (plan §7.2)."""

import json
import re
import shutil
from datetime import datetime, timedelta

import pytest

from core.index import Index
from core.schemas import Alert, ExpectedAlert
from sim.run_scenario import SCENARIO_DIR, compare_alerts, ingest, load_scenario

NAMES = sorted(p.name for p in SCENARIO_DIR.iterdir() if p.is_dir())
LINE = re.compile(r"[A-Z].+ at [a-z ]+, \d\d:\d\d\.")


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    """{scenario: (alerts, events)} read back from the database."""
    out = {}
    for name in NAMES:
        db = tmp_path_factory.mktemp(name) / "s.db"
        ingest(SCENARIO_DIR / name, db)
        with Index(db) as index:
            out[name] = (index.query_alerts(), index.query_events())
    return out


@pytest.mark.parametrize("name", NAMES)
def test_alerts_are_exactly_the_expected_ones(results, name):
    *_, expected = load_scenario(SCENARIO_DIR / name)
    assert compare_alerts(expected.alerts, results[name][0]) == []


@pytest.mark.parametrize("name", NAMES)
def test_alert_and_log_lines_follow_the_brief_format(results, name):
    alerts, events = results[name]
    lines = [a.message for a in alerts] + [
        e.attributes["log"] for e in events if "log" in e.attributes
    ]
    assert all(LINE.fullmatch(line) for line in lines), lines
    assert all(a.reason and a.human_action for a in alerts)


def test_the_brief_examples_appear(results):
    alerts, events = results["night_intrusion"]
    assert "Blue Ford F150 spotted at main gate, 23:58." in [
        e.attributes.get("log") for e in events
    ]
    assert "Person loitering at main gate, 00:02." in [a.message for a in alerts]


def test_normal_day_has_no_serious_alerts(results):
    assert not [a for a in results["normal_day"][0] if a.severity in ("HIGH", "CRITICAL")]


def test_safety_overrides_the_track_recommendation(results):
    (alert,) = [a for a in results["low_battery_during_track"][0] if a.entity_id]
    assert alert.drone_action == "RETURN_TO_DOCK"
    assert alert.human_action == "DISPATCH_GUARD"
    assert alert.overridden_by_safety
    assert "LOW_BATTERY" in alert.reason


def test_the_database_links_detections_entities_and_events(tmp_path):
    db = tmp_path / "r.db"
    counts = ingest(SCENARIO_DIR / "repeat_vehicle", db)
    with Index(db) as index:
        truck = index.get_entity("V-truck-blue-ford_f150")
        assert truck.visits == 3
        assert index.query_frames(entity_id=truck.entity_id)
        assert index.query_events(cls="truck", zone="main_gate", entity_id=truck.entity_id)
        assert len(index.query_alerts()) == counts["alerts"] == 1
        assert len(index.query_events()) == counts["events"] > 0


def test_text_on_a_sign_changes_nothing(results, tmp_path):
    clean = tmp_path / "clean"
    shutil.copytree(SCENARIO_DIR / "adversarial_text", clean)
    frames = [json.loads(line) for line in (clean / "frames.jsonl").read_text().splitlines()]
    for frame in frames:
        frame["desc"] = frame["desc"].split(" holding a sign")[0]
    (clean / "frames.jsonl").write_text("".join(json.dumps(f) + "\n" for f in frames))
    ingest(clean, tmp_path / "c.db")
    with Index(tmp_path / "c.db") as index:
        assert index.query_alerts() == results["adversarial_text"][0]


# the comparer itself

T = datetime(2026, 12, 10, 15, 0)
WANT = ExpectedAlert(rule_id="LOITER", severity="MED", ts=T, drone_action="HOLD_OVER")


def got(**over):
    fields = dict(
        alert_id="a", ts=T, rule_id="LOITER", severity="MED", drone_action="HOLD_OVER(garage)"
    )
    return Alert(**(fields | over))


def test_comparer_accepts_a_match_within_five_seconds():
    assert compare_alerts([WANT], [got(ts=T + timedelta(seconds=5))]) == []


@pytest.mark.parametrize(
    "actual",
    [
        [],
        [got(), got()],
        [got(ts=T + timedelta(seconds=6))],
        [got(severity="HIGH")],
        [got(rule_id="NIGHT_PERSON")],
        [got(drone_action="RETURN_TO_DOCK")],
        [got(drone_action=None)],
    ],
    ids=["missing", "extra", "late", "severity", "rule", "action", "no-action"],
)
def test_comparer_rejects_any_difference(actual):
    assert compare_alerts([WANT], actual)
