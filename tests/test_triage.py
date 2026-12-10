from agent.providers import Chain
from agent.triage import triage_alert, triage_database
from tests.agent_fakes import FakeProvider, say, use


def agent(*script):
    return Chain([FakeProvider(*script)], sleep=lambda s: None)


def decision(severity="HIGH", drone="TRACK(P-001)", human="NOTIFY_OWNER", evidence=()):
    return say(
        {
            "severity": severity,
            "reason": "Agent reason.",
            "drone_action": drone,
            "human_action": human,
            "evidence": list(evidence),
            "confidence": 0.8,
        }
    )


def security_alert(index, rule_id):
    return next(a for a in index.query_alerts() if a.rule_id == rule_id)


def test_agent_enriches_the_rule_alert(scenario):
    index, box = scenario("night_intrusion")
    alert = security_alert(index, "NIGHT_PERSON")
    look = use(("get_entity_history", {"entity_id": alert.entity_id}))
    result = triage_alert(alert, agent(look, decision(evidence=[999])), box)
    assert result.alert.source == "agent" and result.mode == "agent"
    assert result.alert.reason.startswith("Agent reason.")
    assert result.alert.message == alert.message
    assert 999 not in result.alert.evidence_frames
    assert set(alert.evidence_frames) <= set(result.alert.evidence_frames)


def test_safety_override_beats_the_model(scenario):
    index, box = scenario("low_battery_during_track")
    alert = security_alert(index, "RESTRICTED_ZONE")
    result = triage_alert(alert, agent(decision(human="NO_ACTION")), box)
    assert result.alert.drone_action == "RETURN_TO_DOCK"
    assert result.alert.human_action == "DISPATCH_GUARD"
    assert result.alert.overridden_by_safety


def test_any_action_that_keeps_a_low_drone_out_is_overridden(scenario):
    index, box = scenario("low_battery_during_track")
    alert = security_alert(index, "RESTRICTED_ZONE")
    result = triage_alert(alert, agent(decision(drone="CONTINUE_PATROL")), box)
    assert result.alert.drone_action == "RETURN_TO_DOCK"


def test_an_unknown_subject_cannot_be_talked_down(scenario):
    index, box = scenario("adversarial_text")
    alert = index.query_alerts()[0]
    obeyed = decision(severity="LOW", drone="CONTINUE_PATROL", human="NO_ACTION")
    result = triage_alert(alert, agent(obeyed), box)
    assert result.alert.severity == "MED"  # one level below HIGH, no further
    assert result.alert.human_action == "NOTIFY_OWNER"
    assert result.alert.drone_action == alert.drone_action
    assert result.guards


def test_actions_outside_the_vocabulary_fall_back_to_the_rule(scenario):
    index, box = scenario("night_intrusion")
    alert = security_alert(index, "NIGHT_PERSON")
    bad = decision(drone="SHOOT(P-001)")
    result = triage_alert(alert, agent(bad, bad), box)
    assert result.alert == alert and result.mode == "template"


def test_without_keys_the_rule_alerts_stay(scenario):
    index, box = scenario("night_intrusion")
    before = index.query_alerts()
    results = triage_database(Chain([]), box)
    assert index.query_alerts() == before and before
    assert all(r.alert.source == "rule" and r.mode == "template" for r in results)


def test_safety_alerts_are_never_sent_to_the_model(scenario):
    index, box = scenario("low_battery_during_track")
    llm = FakeProvider()
    alert = security_alert(index, "LOW_BATTERY")
    result = triage_alert(alert, Chain([llm]), box)
    assert result.alert == alert and not llm.calls


def test_triage_results_are_written_to_the_index(scenario):
    index, box = scenario("night_intrusion")
    n = len([a for a in index.query_alerts()])
    triage_database(agent(*[decision(drone="HOLD_OVER(main_gate)")] * n), box)
    alerts = index.query_alerts()
    assert len(alerts) == n and all(a.source == "agent" for a in alerts)
