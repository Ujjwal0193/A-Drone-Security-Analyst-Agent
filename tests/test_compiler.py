from datetime import time

import pytest

from agent.providers import Chain
from core.index import Index
from core.schemas import Event
from rules.compiler import MAX_OWNER_RULES, backtest, compile_rule, describe
from tests.agent_fakes import FakeProvider, say

GARAGE_NIGHT = {
    "understood": True,
    "name": "Person near garage at night on weekdays",
    "classes": ["person"],
    "zones": ["garage"],
    "start": "23:00",
    "end": "05:00",
    "days": [0, 1, 2, 3, 4],
    "min_dwell_s": None,
    "severity": "HIGH",
    "drone_action": "HOLD_OVER(garage)",
    "human_action": "NOTIFY_OWNER",
}


def chain(*replies):
    return Chain([FakeProvider(*replies)])


def test_compiles_a_valid_rule_and_describes_it():
    result = compile_rule(
        "Alert me if anyone is near the garage after 11pm on weekdays", chain(say(GARAGE_NIGHT))
    )
    rule = result.rule
    assert result.error == ""
    assert rule.source == "owner" and rule.rule_id == "OWNER_1"
    assert rule.classes == ["person"] and rule.zones == ["garage"]
    assert rule.time_window.start == time(23, 0) and rule.time_window.days == [0, 1, 2, 3, 4]
    assert describe(rule) == (
        "person, zone=garage, 23:00–05:00, Mon–Fri, severity HIGH, "
        "drone HOLD_OVER(garage), owner NOTIFY_OWNER"
    )


def test_unknown_zone_gets_one_retry_then_fails():
    bad = GARAGE_NIGHT | {"zones": ["swimming_pool"]}
    result = compile_rule("anyone at the pool", chain(say(bad), say(bad)))
    assert result.rule is None
    assert "swimming_pool" in result.error


def test_retry_can_fix_the_rule():
    bad = GARAGE_NIGHT | {"zones": ["garage door"]}
    result = compile_rule("anyone at the garage", chain(say(bad), say(GARAGE_NIGHT)))
    assert result.rule is not None and result.rule.zones == ["garage"]


@pytest.mark.parametrize(
    "change",
    [
        {"severity": "CRITICAL"},
        {"drone_action": "FIRE_TASER"},
        {"human_action": "SHOOT"},
        {"classes": ["dragon"]},
        {"start": "23:00", "end": None},
        {"days": [7]},
    ],
)
def test_guardrails_reject_out_of_vocabulary_output(change):
    bad = GARAGE_NIGHT | change
    assert compile_rule("x", chain(say(bad), say(bad))).rule is None


def test_not_a_rule_is_refused_without_inventing_one():
    reply = {"understood": False, "problem": "That is a question, not a rule."}
    result = compile_rule("what's the weather?", chain(say(reply)))
    assert result.rule is None and "question" in result.error


def test_session_limit():
    result = compile_rule("x", chain(say(GARAGE_NIGHT)), existing=MAX_OWNER_RULES)
    assert result.rule is None and "10" in result.error


def test_no_llm_gives_a_clear_error():
    result = compile_rule("anyone at the garage", Chain([]))
    assert result.rule is None and result.error


def test_backtest_counts_matching_arrivals_and_dwell(tmp_path):
    from core.schemas import Entity

    with Index(tmp_path / "t.db") as index:
        index.add_entity(
            Entity(
                entity_id="P1",
                cls="person",
                first_seen="2026-12-10T23:30:00",
                last_seen="2026-12-10T23:40:00",
            )
        )
        index.add_entity(
            Entity(
                entity_id="C1",
                cls="car",
                first_seen="2026-12-10T23:30:00",
                last_seen="2026-12-10T23:40:00",
            )
        )
        for i, (ent, ts, kind, zone, dwell) in enumerate(
            [
                ("P1", "2026-12-10T23:30:00", "ENTERED", "garage", 0),  # Thu night: match
                ("P1", "2026-12-10T23:32:00", "DWELLING", "garage", 120),
                ("C1", "2026-12-10T23:30:00", "ENTERED", "garage", 0),  # wrong class
                ("P1", "2026-12-10T12:00:00", "ENTERED", "garage", 0),  # daytime
                ("P1", "2026-12-10T23:50:00", "ENTERED", "parking", 0),  # wrong zone
            ]
        ):
            index.add_event(
                Event(
                    event_id=f"E{i}",
                    ts=ts,
                    type=kind,
                    entity_id=ent,
                    zone=zone,
                    frame_id=i,
                    dwell_s=dwell,
                )
            )
        rule = compile_rule("x", chain(say(GARAGE_NIGHT))).rule
        hits = backtest(rule, index)
        assert [h["entity_id"] for h in hits] == ["P1"]
        dwell_rule = rule.model_copy(update={"min_dwell_s": 60})
        assert [h["ts"] for h in backtest(dwell_rule, index)] == ["2026-12-10T23:32:00"]


def test_an_enabled_owner_rule_fires_in_a_text_scenario(tmp_path):
    from sim.run_scenario import SCENARIO_DIR, ingest

    bike = GARAGE_NIGHT | {
        "classes": ["person"],
        "zones": ["main_gate"],
        "start": None,
        "end": None,
        "days": None,
        "severity": "MED",
    }
    rule = compile_rule("anyone at the gate", chain(say(bike))).rule
    ingest(SCENARIO_DIR / "night_intrusion", tmp_path / "s.db", extra_rules=[rule])
    with Index(tmp_path / "s.db") as index:
        owner = [a for a in index.query_alerts() if a.rule_id == "OWNER_1"]
    assert len(owner) == 1 and owner[0].severity == "MED" and owner[0].zone == "main_gate"
