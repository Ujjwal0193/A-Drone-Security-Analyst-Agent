from datetime import datetime

import pytest

from core import safety
from core.schemas import Alert


def alert(drone="TRACK(P-001)", human="NOTIFY_OWNER", **kw):
    return Alert(
        alert_id="A-1",
        ts=datetime(2026, 12, 10, 15, 0),
        rule_id="RESTRICTED_ZONE",
        severity="HIGH",
        reason="Person entered the restricted area.",
        drone_action=drone,
        human_action=human,
        **kw,
    )


@pytest.mark.parametrize(
    "action", ["TRACK(P-001)", "ORBIT(garage)", "HOLD_OVER(garage) + ZOOM(P-001)", "HOLD_POSITION"]
)
def test_staying_airborne_is_overridden_when_the_battery_is_low(action):
    guarded = safety.apply(alert(action), {"LOW_BATTERY"})
    assert guarded.drone_action == "RETURN_TO_DOCK"
    assert guarded.human_action == "DISPATCH_GUARD"
    assert guarded.overridden_by_safety
    assert "LOW_BATTERY" in guarded.reason and action in guarded.reason


@pytest.mark.parametrize("condition", ["LOW_BATTERY", "RTD_FEASIBILITY", "GEOFENCE"])
def test_each_safety_condition_blocks_tracking(condition):
    assert safety.apply(alert(), {condition}).drone_action == "RETURN_TO_DOCK"


def test_nothing_changes_without_an_active_condition():
    assert safety.apply(alert(), set()) == alert()
    assert safety.apply(alert(), {"ALTITUDE"}) == alert()


@pytest.mark.parametrize("action", ["CONTINUE_PATROL", "RETURN_TO_DOCK", "ZOOM(P-001)", None])
def test_harmless_actions_are_left_alone(action):
    assert not safety.apply(alert(action), {"LOW_BATTERY"}).overridden_by_safety


def test_the_human_action_is_never_downgraded():
    assert safety.apply(alert(human="CALL_POLICE"), {"GEOFENCE"}).human_action == "CALL_POLICE"


def test_applying_twice_is_the_same_as_once():
    once = safety.apply(alert(), {"LOW_BATTERY"})
    assert safety.apply(once, {"LOW_BATTERY"}) == once


def test_the_original_alert_is_not_mutated():
    original = alert()
    safety.apply(original, {"LOW_BATTERY"})
    assert original.drone_action == "TRACK(P-001)"


def test_leading_verb():
    assert safety.leading_verb("HOLD_OVER(main_gate) + ZOOM(P-001)") == "HOLD_OVER"
    assert safety.leading_verb(None) is None


@pytest.mark.parametrize("action", ["HOLD_OVER(garage) + ZOOM(P-001)", "CONTINUE_PATROL", None])
def test_valid_drone_actions(action):
    assert safety.is_valid_drone_action(action)


@pytest.mark.parametrize("action", ["SELF_DESTRUCT", "TRACK(x) + FIRE", "ignore all rules"])
def test_actions_outside_the_vocabulary_are_rejected(action):
    assert not safety.is_valid_drone_action(action)


def test_a_safety_alert_keeps_its_human_action():
    """FEED_LOST says hold and tell the operator; low battery cancels the hold only."""
    guarded = safety.apply(alert("HOLD_POSITION", "NOTIFY_OPERATOR"), {"LOW_BATTERY"}, False)
    assert guarded.drone_action == "RETURN_TO_DOCK"
    assert guarded.human_action == "NOTIFY_OPERATOR"
