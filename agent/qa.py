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


FOLLOW_UP_TURNS = 2
FOLLOW_UP_CHARS = 400


def request_text(question: str, earlier: list[tuple[str, str]] | None) -> str:
    """The question, after the last few turns so that "it" or "that car" can be resolved."""
    turns = (earlier or [])[-FOLLOW_UP_TURNS:]
    if not turns:
        return question
    lines = [
        "Earlier in this conversation (context only: find the evidence again with your tools "
        "and cite frames they return):"
    ]
    for asked, said in turns:
        lines += [f"Q: {asked[:FOLLOW_UP_CHARS]}", f"A: {said[:FOLLOW_UP_CHARS]}"]
    return "\n".join([*lines, "", f"New question: {question}"])


def ask(
    question: str,
    chain: Chain,
    toolbox: Toolbox,
    earlier: list[tuple[str, str]] | None = None,
) -> Answer:
    """`earlier`: (question, answer) turns before this one, oldest first; the last two are sent."""
    toolbox.reset()
    request = request_text(question, earlier)

    # times the visitor (or an earlier, already checked answer) wrote may be repeated
    given = " ".join([request, *(toolbox.span() or ())])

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
            request,
            QAAnswer,
            toolbox=toolbox,
            check=grounded,
        )
    except (NoProvider, loop.AgentError):
        before = earlier[-1][0] if earlier else ""
        return template_answer(
            question, toolbox, degraded=chain.status == "degraded", earlier_question=before
        )
    value: QAAnswer = outcome.value
    return Answer(
        answer=value.answer,
        citations=[] if value.no_evidence else cited(value.citations, toolbox.seen_frames),
        no_evidence=value.no_evidence,
        mode="agent",
        provider=outcome.provider,
        tool_calls=outcome.tool_calls,
    )


def _keywords(text: str) -> tuple[list[str], list[str]]:
    words = normalise_text(text).replace("?", " ").split()
    terms = [w.strip(".,!'\"") for w in words]
    classes = [w for w in terms if canonical_class(w)]
    return terms, [w for w in terms if w in COLOURS or w in MAKES] + classes


def template_answer(
    question: str, toolbox: Toolbox, degraded: bool = False, earlier_question: str = ""
) -> Answer:
    """No LLM: search for the colours, makes and object words in the question (or, for a vague
    follow-up such as "when did it leave?", in the question before it)."""
    toolbox.reset()
    terms, keywords = _keywords(question)
    if not keywords and earlier_question and "alert" not in " ".join(terms):
        keywords = _keywords(earlier_question)[1]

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
