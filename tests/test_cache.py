"""The committed answer cache that makes the starter questions instant (plan §6.5)."""

import json

import pytest

from agent.prompts import Citation
from agent.qa import Answer
from app import cache, common

ANSWER = Answer(
    answer="At 23:58.",
    citations=[Citation(frame_id=1, ts="2026-12-10T23:58:00")],
    no_evidence=False,
    mode="agent",
    provider="gemini",
)


@pytest.fixture
def cache_file(tmp_path, monkeypatch):
    path = tmp_path / "answers.json"
    monkeypatch.setattr(cache, "CACHE", path)
    cache.load.cache_clear()
    yield path
    cache.load.cache_clear()


def test_cache_round_trip(cache_file):
    cache.save({"night_intrusion::When did the blue truck come?": ANSWER}, {}, {})
    cache.load.cache_clear()
    assert cache.cached_answer("night_intrusion", " When did the blue truck come? ") == ANSWER
    assert cache.cached_answer("night_intrusion", "Something else?") is None


def test_a_bad_cache_file_loads_empty(cache_file):
    cache_file.write_text("{not json")
    assert cache.cached_answer("night_intrusion", "anything") is None
    assert cache.summary("video_day") is None
    assert cache.triage("video_day") == []


def test_a_missing_cache_file_loads_empty(cache_file):
    assert cache.cached_answer("video_day", "Summarise the day.") is None


def test_every_starter_has_a_cached_answer():
    data = json.loads(cache.CACHE.read_text())
    missing = [
        f"{recording}::{question}"
        for recording, questions in common.STARTERS.items()
        for question in questions
        if f"{recording}::{question}" not in data["answers"]
    ]
    assert not missing
    assert "video_day" in data["summary"]


def test_precompute_without_a_model_covers_every_starter(cache_file):
    from agent.providers import Chain
    from scripts import precompute

    before = common.DAY_DB.read_bytes()
    answers, summaries, triage = precompute.build(Chain([]))
    assert set(answers) == {
        cache.key(r, q) for r, questions in common.STARTERS.items() for q in questions
    }
    assert all(a.mode == "template" for a in answers.values())
    assert "video_day" in summaries
    # one triage per security incident of the video day, and the database is left alone
    from core.rules import load_rules

    security = {r.rule_id for r in load_rules() if r.category == "security"}
    with common.day_index() as index:
        expected = {a.incident_id for a in index.query_alerts() if a.rule_id in security}
    assert [t.alert.incident_id for t in triage["video_day"]] == sorted(expected)
    assert common.DAY_DB.read_bytes() == before


@pytest.mark.parametrize(
    "content",
    [
        {
            "version": 1,
            "answers": {"night_intrusion::Q?": {"old": "shape"}},
            "summary": {"video_day": {"x": 1}},
            "triage": {"video_day": [{"alert": {}}]},
        },  # noqa: E501
        {"version": 1, "answers": [], "summary": [], "triage": []},
        {"version": 1, "answers": {"night_intrusion::Q?": None}, "triage": {"video_day": None}},
        [1, 2, 3],
    ],
)
def test_a_stale_or_odd_cache_is_ignored_not_a_crash(cache_file, content):
    cache_file.write_text(json.dumps(content))
    assert cache.cached_answer("night_intrusion", "Q?") is None
    assert cache.summary("video_day") is None
    assert cache.triage("video_day") == []
