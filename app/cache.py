"""Committed answers for the starter questions, the day summary and the day's triage (plan §6.5).

Built offline by scripts/precompute.py, so several evaluators at once never wait on (or spend)
the free LLM quota. `data/cache/` is gitignored, so this lives in `data/precomputed/`.
"""

import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ValidationError

from agent.qa import Answer
from agent.summaries import SummaryResult
from agent.triage import TriageResult

CACHE = Path(__file__).resolve().parents[1] / "data" / "precomputed" / "answers.json"
VERSION = 1


def key(recording: str, question: str) -> str:
    return f"{recording}::{question.strip()}"


@cache
def load() -> dict:
    """The cache file, or an empty cache when it is missing or unreadable."""
    empty = {"version": VERSION, "answers": {}, "summary": {}, "triage": {}}
    try:
        data = json.loads(Path(CACHE).read_text())
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return empty
    # a section of the wrong shape is dropped, not trusted
    return {k: data[k] if isinstance(data.get(k), dict) else v for k, v in empty.items()}


def _valid(model: type[BaseModel], value) -> BaseModel | None:
    """An entry written by an older build may no longer fit the model: skip it."""
    try:
        return model.model_validate(value)
    except (ValidationError, TypeError, ValueError):
        return None


def save(
    answers: dict[str, Answer],
    summaries: dict[str, SummaryResult],
    triage: dict[str, list[TriageResult]],
) -> None:
    data = {
        "version": VERSION,
        "answers": {k: v.model_dump(mode="json") for k, v in answers.items()},
        "summary": {k: v.model_dump(mode="json") for k, v in summaries.items()},
        "triage": {k: [t.model_dump(mode="json") for t in v] for k, v in triage.items()},
    }
    path = Path(CACHE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def cached_answer(recording: str, question: str) -> Answer | None:
    return _valid(Answer, load()["answers"].get(key(recording, question)))


def summary(recording: str) -> SummaryResult | None:
    return _valid(SummaryResult, load()["summary"].get(recording))


def triage(recording: str) -> list[TriageResult]:
    items = load()["triage"].get(recording)
    if not isinstance(items, list):
        return []
    return [t for t in (_valid(TriageResult, item) for item in items) if t is not None]
