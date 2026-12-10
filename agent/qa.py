"""Questions about the recording, answered with cited frames (plan §5.11, §7.3)."""

from collections import Counter
from typing import Literal

from pydantic import BaseModel

from agent import loop
from agent.prompts import Citation, QAAnswer, qa_system
from agent.providers import Chain, NoProvider
from agent.tools import CLOCK, Toolbox
from core.aliases import COLOURS, MAKES, canonical_class, normalise_text


class Answer(BaseModel):
    answer: str
    citations: list[Citation]
    no_evidence: bool
    mode: Literal["agent", "template"]
    degraded: bool = False
    provider: str = ""
    tool_calls: list[dict] = []


def cited(citations: list[Citation], known: dict[int, str]) -> list[Citation]:
    """Drop citations the tools never returned; take each ts from the database."""
    ids = dict.fromkeys(c.frame_id for c in citations if c.frame_id in known)
    return [Citation(frame_id=i, ts=known[i]) for i in ids]


def ask(question: str, chain: Chain, toolbox: Toolbox) -> Answer:
    toolbox.reset()

    given = " ".join([question, *(toolbox.span() or ())])

    def grounded(value: QAAnswer) -> str | None:
        allowed = toolbox.seen_times | {s + sec for s, sec in CLOCK.findall(given)}
        allowed |= {s for s, _ in CLOCK.findall(given)}
        invented = [s + sec for s, sec in CLOCK.findall(value.answer) if s + sec not in allowed]
        if invented:
            return f"no tool returned the time {', '.join(invented)}; copy times exactly"
        if value.no_evidence or cited(value.citations, toolbox.seen_frames):
            return None
        return "cite frame_ids returned by your tools, or set no_evidence to true"

    try:
        outcome = loop.run(
            chain,
            qa_system(toolbox.span(), toolbox.zones()),
            question,
            QAAnswer,
            toolbox=toolbox,
            check=grounded,
        )
    except (NoProvider, loop.AgentError):
        return template_answer(question, toolbox, degraded=chain.status == "degraded")
    value: QAAnswer = outcome.value
    return Answer(
        answer=value.answer,
        citations=[] if value.no_evidence else cited(value.citations, toolbox.seen_frames),
        no_evidence=value.no_evidence,
        mode="agent",
        provider=outcome.provider,
        tool_calls=outcome.tool_calls,
    )


def template_answer(question: str, toolbox: Toolbox, degraded: bool = False) -> Answer:
    """No LLM: search for the colours, makes and object words in the question."""
    toolbox.reset()
    words = normalise_text(question).replace("?", " ").split()
    terms = [w.strip(".,!'\"") for w in words]
    classes = [w for w in terms if canonical_class(w)]
    keywords = [w for w in terms if w in COLOURS or w in MAKES] + classes

    def done(text, citations, no_evidence=False):
        return Answer(
            answer=text,
            citations=citations,
            no_evidence=no_evidence,
            mode="template",
            degraded=degraded,
        )

    nothing = "No evidence in the recording for that."
    if "alert" in " ".join(terms):
        return _alerts_answer(toolbox, done)
    if keywords:
        result = toolbox.search_frames(" ".join(keywords), k=25)
        if not result["rows"]:
            return done(nothing, [], True)
        first, last = result["rows"][0], result["rows"][-1]
        text = (
            f"{' '.join(keywords)}: {result['total']} frames, first at {first['ts'][11:16]} "
            f"(frame {first['frame_id']}), last at {last['ts'][11:16]} "
            f"(frame {last['frame_id']})."
        )
        ids = [Citation(frame_id=r["frame_id"], ts=r["ts"]) for r in (first, last)]
        return done(text, cited(ids, toolbox.seen_frames))
    seen = toolbox.count_objects()["classes"]
    if not seen:
        return done(nothing, [], True)
    parts = [
        f"{info['objects']} {cls} (first at {info['first']['ts'][11:16]}, "
        f"frame {info['first']['frame_id']})"
        for cls, info in seen.items()
    ]
    ids = [Citation(frame_id=info["first"]["frame_id"]) for info in seen.values()]
    return done(f"Objects seen: {', '.join(parts)}.", cited(ids, toolbox.seen_frames))


def _alerts_answer(toolbox: Toolbox, done) -> Answer:
    """Template answer to "what alerts were raised?": counts by rule, first and last."""
    rows = toolbox.list_alerts()["rows"]
    alerts = toolbox.index.query_alerts()
    if not alerts:
        return done("No alerts were raised in this recording.", [])
    counts = Counter((a.rule_id, a.severity) for a in alerts)
    parts = [f"{n} {rule} ({severity})" for (rule, severity), n in counts.most_common()]
    text = f"{len(alerts)} alerts: {', '.join(parts)}."
    with_frames = [r for r in rows if r["evidence_frames"]]
    ids = []
    if with_frames:
        first, last = with_frames[0], with_frames[-1]
        text += (
            f" First at {first['ts'][11:16]} (frame {first['evidence_frames'][0]}), "
            f"last at {last['ts'][11:16]} (frame {last['evidence_frames'][-1]})."
        )
        ids = [
            Citation(frame_id=first["evidence_frames"][0], ts=first["ts"]),
            Citation(frame_id=last["evidence_frames"][-1], ts=last["ts"]),
        ]
    return done(text, cited(ids, toolbox.seen_frames))
