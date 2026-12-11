"""One-sentence video summary and shift report. Code computes the facts; the LLM only phrases."""

import re
from typing import Literal

from pydantic import BaseModel

from agent import loop
from agent.prompts import SUMMARY_SYSTEM, Citation, Summary, summary_request
from agent.providers import Chain, NoProvider
from agent.qa import cited
from agent.tools import Toolbox


class SummaryResult(BaseModel):
    text: str
    citations: list[Citation]
    mode: Literal["agent", "template"]
    provider: str = ""


def facts(toolbox: Toolbox) -> dict:
    toolbox.reset()
    span = toolbox.span()
    entities = toolbox.index.db.execute(
        "SELECT entity_id, cls, visits, tag, first_seen FROM entities ORDER BY first_seen"
    ).fetchall()
    return {
        "from": span[0] if span else None,
        "to": span[1] if span else None,
        "objects": toolbox.count_objects()["classes"],
        "entities": [dict(row) for row in entities],
        "alerts": (alerts := toolbox.list_alerts())["rows"],
        "alert_total": alerts["total"],  # rows are capped; the total is not
        "safety_events": toolbox.query_events(type="SAFETY")["rows"],
    }


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}{'es' if noun == 'bus' else 's'}"


def _objects(data: dict) -> str:
    named = [
        _plural(info["objects"], cls)
        if cls != "person"
        else ("1 person" if info["objects"] == 1 else f"{info['objects']} people")
        for cls, info in data["objects"].items()
    ]
    return ", ".join(named) or "no people or vehicles"


def _video_template(data: dict) -> str:
    if not data["from"]:
        return "Nothing has been recorded."
    return (
        f"Between {data['from'][11:16]} and {data['to'][11:16]} the drone saw {_objects(data)}, "
        f"with {_plural(data['alert_total'], 'alert')} raised."
    )


def _shift_template(data: dict) -> str:
    if not data["from"]:
        return "Nothing has been recorded."
    unknown = [e["entity_id"] for e in data["entities"] if e["tag"] == "unknown"]
    lines = [
        f"Shift {data['from'][:16]} to {data['to'][:16]}: saw {_objects(data)}.",
        f"Unknown: {', '.join(unknown) or 'none'}.",
        f"Alerts: {data['alert_total']}.",
    ]
    lines += [
        f"- {a['ts'][11:16]} [{a['severity']}] {a['message']} Frames {a['evidence_frames']}."
        for a in data["alerts"]
    ]
    return "\n".join(lines)


def _states_alerts(data: dict):
    """A summary must say how many alerts were raised (the number is computed by code)."""
    count = data["alert_total"]

    def check(value: Summary) -> str | None:
        if re.search(rf"\b{count}\b[^.]*\balerts?\b", value.text.lower()):
            return None
        return f"state the number of alerts raised, which is {count} (write the digits)"

    return check


def _summarise(kind: str, template, chain: Chain, toolbox: Toolbox) -> SummaryResult:
    data = facts(toolbox)
    known = dict(toolbox.seen_frames)
    try:
        outcome = loop.run(
            chain, SUMMARY_SYSTEM, summary_request(kind, data), Summary, check=_states_alerts(data)
        )
    except (NoProvider, loop.AgentError):
        firsts = [Citation(frame_id=i["first"]["frame_id"]) for i in data["objects"].values()]
        alerts = [Citation(frame_id=f) for a in data["alerts"] for f in a["evidence_frames"]]
        return SummaryResult(
            text=template(data), citations=cited(firsts + alerts, known), mode="template"
        )
    value: Summary = outcome.value
    return SummaryResult(
        text=value.text,
        citations=cited(value.citations, known),
        mode="agent",
        provider=outcome.provider,
    )


def video_summary(chain: Chain, toolbox: Toolbox) -> SummaryResult:
    return _summarise("video", _video_template, chain, toolbox)


def shift_report(chain: Chain, toolbox: Toolbox) -> SummaryResult:
    return _summarise("shift", _shift_template, chain, toolbox)
