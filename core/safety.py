"""Safety over security (plan §5.11). Runs in code after any rule or LLM recommendation."""

import re

from core.schemas import Alert

DRONE_ACTIONS = frozenset(
    "HOLD_OVER ZOOM TRACK ORBIT CONTINUE_PATROL RETURN_TO_DOCK HOLD_POSITION "
    "ADJUST_ALTITUDE".split()
)
# Ordered from the weakest to the strongest response.
HUMAN_ACTIONS = (
    "NO_ACTION",
    "NOTIFY_OWNER",
    "NOTIFY_OPERATOR",
    "DISPATCH_GUARD",
    "CALL_POLICE",
)
BLOCKING = ("LOW_BATTERY", "RTD_FEASIBILITY", "GEOFENCE")
KEEPS_DRONE_OUT = frozenset({"HOLD_OVER", "TRACK", "ORBIT", "HOLD_POSITION"})

_ACTION = re.compile(r"([A-Z_]+)(?:\([\w .-]*\))?")


def _verbs(action: str) -> list[str | None]:
    matches = (_ACTION.fullmatch(part.strip()) for part in action.split("+"))
    return [m.group(1) if m else None for m in matches]


def leading_verb(action: str | None) -> str | None:
    return _verbs(action)[0] if action else None


def is_valid_drone_action(action: str | None) -> bool:
    return action is None or all(verb in DRONE_ACTIONS for verb in _verbs(action))


def apply(alert: Alert, active: set[str], escalate_human: bool = True) -> Alert:
    """Return the alert, or a corrected copy if it would keep an unsafe drone in the air."""
    blocking = [name for name in BLOCKING if name in active]
    action = alert.drone_action
    if not blocking or not action or not KEEPS_DRONE_OUT.intersection(_verbs(action)):
        return alert
    human = alert.human_action
    weaker = human not in HUMAN_ACTIONS or (
        HUMAN_ACTIONS.index(human) < HUMAN_ACTIONS.index("DISPATCH_GUARD")
    )
    if escalate_human and weaker:
        human = "DISPATCH_GUARD"
    note = f"Safety override ({', '.join(blocking)}): {action} replaced with RETURN_TO_DOCK."
    return alert.model_copy(
        update={
            "drone_action": "RETURN_TO_DOCK",
            "human_action": human,
            "overridden_by_safety": True,
            "reason": f"{alert.reason} {note}".strip(),
        }
    )
