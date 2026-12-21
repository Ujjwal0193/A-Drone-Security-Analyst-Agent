"""The live monitor's player data: one clock (the video) drives the clock, telemetry and alerts.

The browser picks the latest feed snapshot and telemetry sample at or before the playhead;
`player.feed_at` and `player.telemetry_at` do the same here, so these tests read what a
visitor sees at a given time.
"""

from datetime import datetime

from agent.triage import TriageResult
from app import common, player, replay


def _build(triaged=None):
    with common.day_index() as index:
        return player.build(index, triaged or {})


def _t(data, hhmmss: str) -> float:
    with common.day_index() as index:
        spans = replay.spans(index.segments())
    return replay.playhead_of(spans, datetime.fromisoformat(f"2026-12-10T{hhmmss}"))


def test_segments_play_back_to_back_from_the_static_clips():
    data = _build()
    segs = data["segments"]
    assert segs[0]["id"] == "s1" and segs[0]["offset"] == 0
    for before, after in zip(segs, segs[1:]):
        assert after["offset"] == before["offset"] + before["seconds"]
    assert data["total"] == segs[-1]["offset"] + segs[-1]["seconds"]
    for seg in segs:
        assert seg["src"] == f"app/static/clips/{seg['id']}.mp4"
        assert (common.ROOT / "app" / "static" / "clips" / f"{seg['id']}.mp4").is_file()


def test_at_the_start_there_are_no_alerts():
    data = _build()
    assert "No alerts yet" in player.feed_at(data, 0.0)


def test_at_16_40_45_the_stairs_incident_shows_the_safety_override():
    data = _build()
    html = player.feed_at(data, _t(data, "16:40:45"))
    assert "restricted area" in html
    assert "Safety override" in html


def test_before_the_battery_drop_there_is_no_override():
    data = _build()
    html = player.feed_at(data, _t(data, "16:40:20"))
    assert "restricted area" in html
    assert "Safety override" not in html


def test_telemetry_follows_the_playhead():
    data = _build()
    assert player.telemetry_at(data, _t(data, "16:40:45"))["battery"] < 20
    assert player.telemetry_at(data, 0.0)["battery"] > 90


def test_the_cached_agent_triage_is_shown_with_its_alert():
    with common.day_index() as index:
        first = index.query_alerts()[0]
    enriched = first.model_copy(update={"reason": "Several people on the stairs at once."})
    result = TriageResult(alert=enriched, mode="agent", provider="gemini", guards=[])
    data = _build({first.alert_id: result})
    html = player.feed_at(data, _t(data, "16:40:05"))
    assert "Agent triage (gemini): Several people on the stairs at once." in html


def test_untrusted_text_is_escaped():
    with common.day_index() as index:
        first = index.query_alerts()[0]
    evil = first.model_copy(update={"reason": "<script>alert(1)</script>"})
    result = TriageResult(alert=evil, mode="agent", provider="gemini", guards=[])
    data = _build({first.alert_id: result})
    html = player.feed_at(data, data["total"])
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_start_position_is_clamped():
    data = _build()
    assert player.start_at(data, "99999") == data["total"]
    assert player.start_at(data, "-5") == 0.0
    assert player.start_at(data, "abc") == 0.0
    assert player.start_at(data, "12.5") == 12.5


# "Now seeing" caption and event log under the video (what the frame shows, in words)


def test_the_first_frame_is_described_at_the_start():
    data = _build()
    assert player.caption_at(data, 0.0)["text"].startswith("A blue car is parked")


def test_a_caption_never_leaks_into_the_next_segment():
    data = _build()
    with common.day_index() as index:
        seg_of = {f["frame_id"]: f["segment_id"] for f in index.query_frames()}
    for seg in data["segments"]:
        for t in (seg["offset"], seg["offset"] + seg["seconds"] / 2):
            row = player.caption_at(data, t)
            assert row is None or row["seg"] == seg["id"]
    assert all(seg_of[row["frame_id"]] == row["seg"] for row in data["captions"] if row["text"])


def test_captions_are_plain_text():
    data = _build()
    texts = [row["text"] for row in data["captions"]]
    assert sum(1 for t in texts if t) > 100
    assert not any("<" in t or ">" in t for t in texts)


def test_the_log_shows_the_latest_lines_up_to_the_playhead():
    data = _build()
    early = player.log_at(data, 0.0)
    assert "Blue car spotted at driveway, 08:12." in [row["line"] for row in early]
    later = player.log_at(data, _t(data, "08:12:11"))
    assert "Yellow car spotted at driveway, 08:12." in [row["line"] for row in later]
    assert len(later) <= player.LOG_LINES
    assert [row["t"] for row in later] == sorted(row["t"] for row in later)


def test_the_log_never_shows_the_future():
    data = _build()
    t = _t(data, "16:40:20")
    assert all(row["t"] <= t for row in player.log_at(data, t))


def test_the_triage_note_lists_the_tools_the_agent_called():
    with common.day_index() as index:
        first = index.query_alerts()[0]
    calls = [{"name": "get_entity_history", "args": {}}, {"name": "get_drone_state", "args": {}}]
    result = TriageResult(alert=first, mode="agent", provider="gemini", guards=[], tool_calls=calls)
    data = _build({first.alert_id: result})
    html = player.feed_at(data, data["total"])
    assert "Tools used: get_entity_history, get_drone_state" in html
