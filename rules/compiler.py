"""Plain-English owner rules (plan §5.10): LLM -> JSON -> checked Rule -> plain words -> back-test.

The LLM only fills a small JSON form. Code checks every field against the vocabularies; anything
unknown gets one repair round, then the rule is refused. Owner rules can't be CRITICAL (that level
belongs to drone safety) and can't recommend actions outside the vocabulary.
"""

import json
from datetime import datetime, time

from pydantic import BaseModel

from agent import loop
from agent.providers import Chain, NoProvider
from core import safety
from core.aliases import ZONES
from core.index import Index
from core.rules import applies
from core.schemas import Rule, TimeWindow

MAX_OWNER_RULES = 10
OWNER_SEVERITIES = ("LOW", "MED", "HIGH")
CLASSES = ("person", "car", "truck", "bus", "motorcycle", "bicycle", "animal")
ALL_DAY = (time(0, 0), time(23, 59, 59))  # a days-only window
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

COMPILER_SYSTEM = f"""You turn a property owner's sentence into one security alert rule.
Reply with ONE JSON object and nothing else:
{{"understood": true, "name": short title, "classes": [..], "zones": [..],
  "start": "HH:MM" or null, "end": "HH:MM" or null, "days": [0-6] or null,
  "min_dwell_s": seconds or null, "severity": "LOW"|"MED"|"HIGH",
  "drone_action": action or null, "human_action": action or null}}
If the sentence is not an alert rule, reply {{"understood": false, "problem": "why"}}.

Allowed values (use them exactly; never invent new ones):
- classes: {", ".join(CLASSES)}. Empty list = any object. "anyone"/"someone" = person;
  "vehicle" = car, truck, bus, motorcycle; "pickup" = truck; "bike" = bicycle; "dog" = animal.
- zones: {", ".join(ZONES)}. Empty list = anywhere. "front door"/"porch"/"entrance" =
  building_entrance; "gate" = main_gate; "car park" = parking; "fence" = perimeter_fence.
- days: 0=Monday ... 6=Sunday; null = every day. "weekdays" = [0,1,2,3,4], "weekends" = [5,6].
- start/end: 24-hour local time. "after 11pm" = start 23:00, end 05:00 (night ends at dawn).
  "at night" = 22:00-05:00. Both null = any time. A window may wrap midnight.
- min_dwell_s: only when the owner gives a duration ("for more than 5 minutes" = 300).
- severity: HIGH for intruders, night or restricted places; MED for loitering or repeat
  visitors; LOW for information only. Never CRITICAL.
- drone_action: one of {", ".join(sorted(safety.DRONE_ACTIONS))}; HOLD_OVER(zone) and
  ORBIT(zone) take a zone name, ZOOM and TRACK take "entity"; or null.
- human_action: one of {", ".join(safety.HUMAN_ACTIONS)}; default NOTIFY_OWNER.
"""


class RuleDraft(BaseModel):
    understood: bool = True
    problem: str = ""
    name: str = ""
    classes: list[str] = []
    zones: list[str] = []
    start: str | None = None
    end: str | None = None
    days: list[int] | None = None
    min_dwell_s: float | None = None
    severity: str = "MED"
    drone_action: str | None = None
    human_action: str | None = "NOTIFY_OWNER"


class CompileResult(BaseModel):
    rule: Rule | None = None
    plain: str = ""
    error: str = ""
    provider: str = ""
    draft: dict = {}


def _clock(value: str) -> bool:
    try:
        datetime.strptime(value, "%H:%M")
    except (TypeError, ValueError):
        return False
    return True


def problems(draft: RuleDraft) -> str | None:
    """Everything wrong with the draft, in one message the model can act on."""
    if not draft.understood:
        return None
    found = []
    if bad := [c for c in draft.classes if c not in CLASSES]:
        found.append(f"unknown classes {bad}; use {list(CLASSES)}")
    if bad := [z for z in draft.zones if z not in ZONES]:
        found.append(f"unknown zones {bad}; use {list(ZONES)}")
    if (draft.start is None) != (draft.end is None):
        found.append("give both start and end, or neither")
    elif draft.start is not None and not (_clock(draft.start) and _clock(draft.end)):
        found.append("start and end must be HH:MM")
    if draft.days is not None and any(d not in range(7) for d in draft.days):
        found.append("days must be 0-6")
    if draft.severity not in OWNER_SEVERITIES:
        found.append(f"severity must be one of {list(OWNER_SEVERITIES)}")
    if not safety.is_valid_drone_action(draft.drone_action):
        found.append(f"drone_action must use {sorted(safety.DRONE_ACTIONS)}")
    if draft.human_action is not None and draft.human_action not in safety.HUMAN_ACTIONS:
        found.append(f"human_action must be one of {list(safety.HUMAN_ACTIONS)}")
    if draft.min_dwell_s is not None and draft.min_dwell_s < 0:
        found.append("min_dwell_s can't be negative")
    return "; ".join(found) or None


def to_rule(draft: RuleDraft, number: int) -> Rule:
    window = None
    if draft.start is not None:
        window = TimeWindow(start=draft.start, end=draft.end, days=draft.days)
    elif draft.days is not None:
        window = TimeWindow(start=ALL_DAY[0], end=ALL_DAY[1], days=draft.days)
    return Rule(
        rule_id=f"OWNER_{number}",
        name=draft.name or f"Owner rule {number}",
        source="owner",
        classes=draft.classes,
        zones=draft.zones,
        time_window=window,
        min_dwell_s=draft.min_dwell_s,
        severity=draft.severity,
        default_drone_action=draft.drone_action,
        default_human_action=draft.human_action,
        params={"message": f"{draft.name or 'Owner rule'}: {{subject}}"},
    )


def _days(days: list[int] | None) -> str | None:
    if days is None:
        return None
    if days == [0, 1, 2, 3, 4]:
        return "Mon–Fri"
    if days == [5, 6]:
        return "Sat–Sun"
    return ", ".join(DAY_NAMES[d] for d in days)


def describe(rule: Rule) -> str:
    """The rule in plain words, shown to the owner before they enable it."""
    parts = [", ".join(rule.classes) or "any object", f"zone={'/'.join(rule.zones) or 'any'}"]
    window = rule.time_window
    if window and (window.start, window.end) != ALL_DAY:
        parts.append(f"{window.start:%H:%M}–{window.end:%H:%M}")
    if window and (days := _days(window.days)):
        parts.append(days)
    if rule.min_dwell_s:
        parts.append(f"dwell ≥ {rule.min_dwell_s:.0f} s")
    parts.append(f"severity {rule.severity}")
    parts.append(f"drone {rule.default_drone_action or '-'}")
    parts.append(f"owner {rule.default_human_action or '-'}")
    return ", ".join(parts)


def compile_rule(text: str, chain: Chain, existing: int = 0) -> CompileResult:
    if existing >= MAX_OWNER_RULES:
        return CompileResult(error=f"At most {MAX_OWNER_RULES} owner rules per session.")
    try:
        outcome = loop.run(chain, COMPILER_SYSTEM, text, RuleDraft, check=problems)
    except NoProvider:
        return CompileResult(
            error="No AI model is reachable right now, so rules can't be compiled."
        )
    except loop.AgentError as exc:
        return CompileResult(error=f"Couldn't turn that into a valid rule: {exc}")
    draft: RuleDraft = outcome.value
    if not draft.understood:
        return CompileResult(
            error=draft.problem or "That isn't an alert rule.", provider=outcome.provider
        )
    rule = to_rule(draft, existing + 1)
    return CompileResult(
        rule=rule, plain=describe(rule), provider=outcome.provider, draft=draft.model_dump()
    )


def backtest(rule: Rule, index: Index) -> list[dict]:
    """Where this rule would have fired in the recorded day: once per entity and zone."""
    rows = index.db.execute(
        "SELECT e.ts, e.type, e.entity_id, e.zone, e.frame_id, e.dwell_s, n.cls "
        "FROM events e JOIN entities n ON n.entity_id = e.entity_id ORDER BY e.ts"
    ).fetchall()
    hits, fired = [], set()
    for ts, kind, entity_id, zone, frame_id, dwell_s, cls in rows:
        moment = datetime.fromisoformat(ts)
        if (entity_id, zone) in fired or not applies(rule, cls, zone, moment):
            continue
        if rule.min_dwell_s is not None:
            if (dwell_s or 0) < rule.min_dwell_s:
                continue
        elif kind not in ("ENTERED", "MOVED"):
            continue
        fired.add((entity_id, zone))
        hits.append(
            {"ts": ts, "entity_id": entity_id, "zone": zone, "frame_id": frame_id, "cls": cls}
        )
    return hits


def to_json(rule: Rule) -> str:
    return json.dumps(rule.model_dump(mode="json"), indent=2)
