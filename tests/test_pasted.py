"""A scenario pasted by a visitor: parsed, checked and run like a built-in one (plan §6.7)."""

from datetime import datetime

import pytest

from core.index import Index
from sim import pasted
from sim.run_scenario import ingest

NIGHT_VISIT = """zone: main_gate
23:58 person at main gate
23:58:04 person at main gate
23:58:08 person standing at main gate
23:58:12 person at main gate
"""


def test_a_pasted_night_visit_raises_night_person(tmp_path):
    frames, zone = pasted.parse(NIGHT_VISIT)
    assert zone == "main_gate" and len(frames) == 4
    pasted.write_folder(frames, zone, tmp_path / "scenario")
    ingest(tmp_path / "scenario", tmp_path / "s.db")
    with Index(tmp_path / "s.db") as index:
        rules = {a.rule_id for a in index.query_alerts()}
    assert "NIGHT_PERSON" in rules
    assert "FEED_LOST" not in rules  # the drone arrives as the first frame comes in


def test_the_zone_line_is_optional_and_defaults_to_the_main_gate():
    frames, zone = pasted.parse("08:00 blue car on the driveway")
    assert zone == "main_gate"
    assert frames[0].ts == datetime(2026, 12, 10, 8, 0)
    assert frames[0].desc == "blue car on the driveway"


def test_times_after_midnight_roll_to_the_next_day():
    frames, _ = pasted.parse("23:59 person at main gate\n00:01 person at main gate")
    assert [f.ts for f in frames] == [datetime(2026, 12, 10, 23, 59), datetime(2026, 12, 11, 0, 1)]
    assert [f.frame_id for f in frames] == [1, 2]


def test_bad_lines_are_reported_with_line_numbers():
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("08:00 car at gate\nno time here\n25:61 person\n08:02 " + "x" * 201)
    problems = error.value.problems
    assert "line 2: no time at the start (expected HH:MM)" in problems
    assert "line 3: 25:61 is not a time of day" in problems
    assert "line 4: description longer than 200 characters" in problems


def test_empty_and_oversized_pastes_are_refused():
    for text in ("", "   \n\n", "zone: parking\n"):
        with pytest.raises(pasted.PasteError) as error:
            pasted.parse(text)
        expected = "nothing to run: add lines like '23:58 person at main gate'"
        assert error.value.problems == [expected]
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("08:00 car\n" * 201)
    assert error.value.problems == ["too many lines (at most 200)"]
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("08:00 " + "car " * 6000)
    assert error.value.problems == ["too long (at most 20000 characters)"]


def test_unknown_zone_is_refused():
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("zone: roof\n08:00 person on the roof")
    assert error.value.problems[0].startswith("line 1: unknown zone 'roof' (use one of: ")


def test_a_line_without_a_description_is_refused():
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("08:00\n08:01 car")
    assert error.value.problems == ["line 1: no description after the time"]


def test_gaps_longer_than_the_feed_timeout_are_flagged():
    frames, _ = pasted.parse("08:00 car\n08:00:04 car\n08:00:30 car")
    assert pasted.gaps(frames) == ["08:00:04 to 08:00:30: 26 s without a frame"]
    assert pasted.gaps(pasted.parse("08:00 car\n08:00:04 car")[0]) == []


def test_a_time_going_backwards_in_the_day_is_refused():
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("10:00 car\n09:59 car")
    assert error.value.problems == [
        "line 2: 09:59 is earlier than the line before (lines must be in time order)"
    ]


def test_only_one_evening_to_morning_roll_over_midnight_is_allowed():
    frames, _ = pasted.parse("23:59 person\n00:00:04 person")
    assert frames[1].ts.day == 11
    with pytest.raises(pasted.PasteError):
        pasted.parse("23:59 person\n00:00:04 person\n23:59:30 person\n00:00:10 person")


def test_a_scenario_longer_than_two_hours_is_refused():
    with pytest.raises(pasted.PasteError) as error:
        pasted.parse("08:00 car\n10:00:01 car")
    assert error.value.problems == ["the scenario spans 2:00:01; keep it within 2 hours"]
