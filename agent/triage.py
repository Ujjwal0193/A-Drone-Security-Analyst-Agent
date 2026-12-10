"""Triage a rule alert with the agent, then apply the code guards (plan §5.11).

The alert is never removed. With no LLM, or an unusable reply, the rule's alert stays as is.
"""

from typing import Literal

from pydantic import BaseModel

from agent import loop
from agent.prompts import TriageDecision, triage_request, triage_system
from agent.providers import Chain, NoProvider
from agent.tools import Toolbox
from core import safety
from core.rules import SEVERITIES
from core.schemas import Alert


class TriageResult(BaseModel):
    alert: Alert
    mode: Literal["agent", "template"]
    guards: list[str] = []  # what code changed in the model's decision
    confidence: float | None = None
    provider: str = ""
    tool_calls: list[dict] = []


def _rank(human: str | None) -> int:
    return safety.HUMAN_ACTIONS.index(human) if human in safety.HUMAN_ACTIONS else 0


def triage_alert(alert: Alert, chain: Chain, toolbox: Toolbox) -> TriageResult:
    rule = toolbox.rules.get(alert.rule_id)
    if rule is None or rule.category == "safety":
        return TriageResult(alert=alert, mode="template")  # the LLM never decides drone safety
    toolbox.reset()
    fields = (
        "alert_id ts rule_id severity zone entity_id message reason drone_action "
        "human_action evidence_frames"
    )
    try:
        outcome = loop.run(
            chain,
            triage_system(toolbox.span(), toolbox.zones()),
            triage_request(alert.model_dump(mode="json", include=set(fields.split()))),
            TriageDecision,
            toolbox=toolbox,
        )
    except (NoProvider, loop.AgentError):
        return TriageResult(alert=alert, mode="template")
    decision: TriageDecision = outcome.value
    guarded, guards = _guard(alert, decision, toolbox)
    return TriageResult(
        alert=guarded,
        mode="agent",
        guards=guards,
        confidence=decision.confidence,
        provider=outcome.provider,
        tool_calls=outcome.tool_calls,
    )


def _guard(alert: Alert, decision: TriageDecision, toolbox: Toolbox) -> tuple[Alert, list[str]]:
    guards = []
    severity, drone, human = decision.severity, decision.drone_action, decision.human_action
    entity = toolbox.index.get_entity(alert.entity_id) if alert.entity_id else None
    if not (entity and entity.tag == "whitelisted"):
        floor = max(SEVERITIES.index(alert.severity) - 1, 0)
        if SEVERITIES.index(severity) < floor:
            severity = SEVERITIES[floor]
            guards.append(f"severity held at {severity}: subject is not whitelisted")
        if _rank(alert.human_action) and not _rank(human):
            human = "NOTIFY_OWNER"
            guards.append("a person is still told: subject is not whitelisted")
        if severity in ("HIGH", "CRITICAL", "MED") and drone == "CONTINUE_PATROL":
            drone = alert.drone_action or drone
            guards.append("drone does not leave an unknown subject")
    frames = {*alert.evidence_frames, *(f for f in decision.evidence if f in toolbox.seen_frames)}
    result = alert.model_copy(
        update={
            "severity": severity,
            "reason": decision.reason,
            "drone_action": drone,
            "human_action": human,
            "evidence_frames": sorted(frames),
            "source": "agent",
            "overridden_by_safety": False,
        }
    )
    state = toolbox.get_drone_state(alert.ts.isoformat())
    active = set(state["active_safety_conditions"]) & set(safety.BLOCKING)
    if not (active or alert.overridden_by_safety):
        return result, guards
    why = ", ".join(sorted(active)) or "set by the rule engine"
    if result.drone_action != "RETURN_TO_DOCK":
        guards.append(f"safety override ({why}): {result.drone_action} -> RETURN_TO_DOCK")
        result.reason += (
            f" Safety override ({why}): {result.drone_action} replaced with RETURN_TO_DOCK."
        )
        result.drone_action = "RETURN_TO_DOCK"
    else:
        result.reason += f" Safety condition active ({why})."
    if _rank(result.human_action) < _rank("DISPATCH_GUARD"):
        guards.append("a guard covers for the returning drone")
        result.human_action = "DISPATCH_GUARD"
    result.overridden_by_safety = True
    return result, guards


def triage_database(chain: Chain, toolbox: Toolbox) -> list[TriageResult]:
    """Triage every security alert not yet triaged and store the enriched alerts."""
    results = []
    for alert in toolbox.index.query_alerts():
        if alert.source == "agent" or toolbox.rules[alert.rule_id].category != "security":
            continue
        result = triage_alert(alert, chain, toolbox)
        if result.mode == "agent":
            toolbox.index.add_alert(result.alert)
            toolbox.index.db.commit()
        results.append(result)
    return results
