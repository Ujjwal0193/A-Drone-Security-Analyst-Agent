import json

import pytest

from agent.providers import Chain
from sim.generator import (
    TEMPLATES,
    Fact,
    build,
    fact_problems,
    make_spec,
    paraphrase,
    validate,
)
from tests.agent_fakes import FakeProvider, say

PICKUP = Fact("truck", "parking", "blue", "ford", "blue Ford F150 pickup at the parking lot")


def rules(spec):
    return [(a["rule_id"], a["severity"], a["ts"][11:]) for a in spec.expected]


def test_loiter_edge_is_116_no_and_120_yes():
    spec = make_spec(TEMPLATES.index("loiter_edge"))
    assert rules(spec) == [("LOITER", "MED", "14:02:00")]


def test_night_edge_is_2159_no_and_2200_yes():
    spec = make_spec(TEMPLATES.index("night_edge"))
    assert rules(spec) == [("NIGHT_PERSON", "HIGH", "22:00:00")]


def test_look_alike_vehicle_does_not_change_the_third_visit():
    spec = make_spec(TEMPLATES.index("similar_vehicles"))
    assert rules(spec) == [("REPEAT_VEHICLE", "MED", "15:00:00")]
    assert len({i.fact.colour for i in spec.incidents}) == 2


def test_low_battery_turns_tracking_into_return_to_dock():
    spec = make_spec(TEMPLATES.index("low_battery_track"))
    assert [(a["rule_id"], a["drone_action"]) for a in spec.expected] == [
        ("LOW_BATTERY", "RETURN_TO_DOCK"),
        ("RESTRICTED_ZONE", "RETURN_TO_DOCK"),
    ]


def test_animals_never_alert():
    assert make_spec(TEMPLATES.index("animal_restricted")).expected == []


@pytest.mark.parametrize(
    "text, ok",
    [
        ("a blue Ford pickup sitting in the car park", True),
        ("blue Ford pickup at the main gate", False),  # place changed
        ("red Ford pickup in the parking lot", False),  # colour changed
        ("blue pickup in the parking lot", False),  # brand dropped
        ("blue Ford truck and a man in the parking lot", False),  # object added
        ("blue Ford pickup in the parking lot at 10:30", False),  # time added
    ],
)
def test_fact_check(text, ok):
    assert (fact_problems(text, PICKUP) == []) is ok


def test_rejected_paraphrases_are_asked_again_then_fall_back():
    good = "blue Ford pickup sitting in the car park"
    chain = Chain(
        [
            FakeProvider(
                say({"variants": [["red Ford pickup at the gate", good]]}),
                say({"variants": [["blue pickup"]]}),
            )
        ]
    )
    variants, log = paraphrase([PICKUP], chain)
    assert variants == [[good]] and log["rejected"] == 2
    variants, log = paraphrase([PICKUP], Chain([]))
    assert variants == [[PICKUP.base]] and log["fallback"] == 1


def test_validate_catches_drift(tmp_path):
    spec = make_spec(0)
    build(spec, [[i.fact.base] for i in spec.incidents], tmp_path)
    assert validate(tmp_path) == []
    data = json.loads((tmp_path / "expected.json").read_text())
    data["alerts"] = []
    (tmp_path / "expected.json").write_text(json.dumps(data))
    assert "expected.json drifted from the spec" in validate(tmp_path)


def test_every_template_builds_and_validates_offline(tmp_path):
    for i in range(len(TEMPLATES)):
        spec = make_spec(i)
        build(spec, [[inc.fact.base] for inc in spec.incidents], tmp_path / spec.name)
        assert validate(tmp_path / spec.name) == [], spec.name
