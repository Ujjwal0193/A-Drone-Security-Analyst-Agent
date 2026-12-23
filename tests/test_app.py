"""The Streamlit app, driven headless with AppTest. No test here may reach a real LLM."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent import providers
from agent.providers import Chain
from app import common
from sim.run_scenario import SCENARIO_DIR, load_scenario
from tests.agent_fakes import FakeProvider, say, use

APP = Path(__file__).resolve().parents[1] / "app"
SCENARIOS = sorted(p.name for p in SCENARIO_DIR.iterdir() if p.is_dir())
KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY")
PAGES = [
    f"views/{name}.py"
    for name in ("start", "monitor", "timeline", "ask", "scenarios", "rule_book", "about")
]


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    # set to empty rather than delete, so that .env cannot fill them back in
    for key in KEYS:
        monkeypatch.setenv(key, "")


@pytest.fixture(autouse=True)
def empty_cache(tmp_path, monkeypatch):
    """Pages answer live unless a test gives them a cache (the committed one is tested apart)."""
    from app import cache

    monkeypatch.setattr(cache, "CACHE", tmp_path / "no-cache.json")
    # nor may the local, gitignored LLM reply cache answer for a model
    monkeypatch.setattr(common, "from_env", lambda: providers.from_env(cache_path=None))
    cache.load.cache_clear()
    yield
    cache.load.cache_clear()


def run_page(relative: str, **state) -> AppTest:
    at = AppTest.from_file(str(APP / relative), default_timeout=30)
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def texts(at: AppTest) -> str:
    parts = [*at.markdown, *at.warning, *at.info, *at.success, *at.caption, *at.error]
    return "\n".join(str(p.value) for p in parts)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_opens_from_the_home_entrypoint(page):
    at = run_page("Home.py")
    assert not at.exception
    at.switch_page(page).run()
    assert not at.exception


@pytest.mark.parametrize("page", PAGES)
def test_missing_keys_show_the_degraded_badge(page):
    at = run_page(page)
    assert not at.exception
    assert any("Degraded mode" in w.value for w in at.warning)


def test_the_start_page_explains_real_vs_simulated():
    at = run_page("views/start.py")
    assert not at.exception
    assert "What is real and what is simulated" in [e.label for e in at.expander]
    assert "What the brief asks for, and where to find it" in [h.value for h in at.subheader]
    code = "\n".join(c.value for c in at.code)
    assert "spotted at main gate" in code and "loitering at main gate" in code
    assert "truck events in total" in code


def test_rules_page_lists_the_twelve_builtin_rules():
    at = run_page("views/rule_book.py")
    assert not at.exception
    assert len(at.dataframe[0].value) == 12
    assert "library stairs" in texts(at)


def test_recordings_put_the_video_day_first_then_every_scenario():
    assert list(common.RECORDINGS) == ["video_day", *SCENARIOS]
    assert common.recording_db("video_day") == common.DAY_DB


def test_a_working_provider_shows_no_degraded_badge():
    at = run_page("views/about.py", chain=Chain([FakeProvider()]))
    assert not any("Degraded mode" in w.value for w in at.warning)


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_runner_shows_every_expected_alert(name):
    at = run_page("views/scenarios.py")
    assert at.selectbox(key="scenario").options == SCENARIOS
    at.selectbox(key="scenario").set_value(name)
    at.button(key="run").click().run()
    assert not at.exception

    expected = load_scenario(SCENARIO_DIR / name)[2].alerts
    metrics = {m.label: int(m.value) for m in at.metric}
    assert metrics["Alerts"] == len(expected)
    assert metrics["Frames"] > 0
    if expected:
        shown = at.dataframe[0].value
        assert sorted(shown["rule"]) == sorted(a.rule_id for a in expected)
    assert any("match the expected" in s.value for s in at.success)


def test_a_keyless_question_gets_a_cited_template_answer():
    at = run_page("views/ask.py", recording="night_intrusion")
    at.chat_input[0].set_value("When did the blue truck come?").run()
    assert not at.exception
    assert [m.name for m in at.chat_message] == ["user", "assistant"]
    reply = at.chat_message[1]
    assert any("frame 1" in m.value for m in reply.markdown)
    assert any("Template answer" in c.value for c in reply.caption)
    assert reply.expander[0].label == "Tool calls (0)"


def test_an_agent_answer_lists_its_tool_calls():
    script = (
        use(("search_frames", {"text": "blue truck"})),
        say({"answer": "At 23:58.", "citations": [{"frame_id": 1}], "no_evidence": False}),
    )
    at = run_page("views/ask.py", recording="night_intrusion", chain=Chain([FakeProvider(*script)]))
    at.chat_input[0].set_value("When did the blue truck come?").run()
    assert not at.exception
    reply = at.chat_message[1]
    assert reply.expander[0].label == "Tool calls (1)"
    assert "search_frames" in reply.expander[0].code[0].value
    assert any("fake" in c.value for c in reply.caption)


def test_a_starter_question_is_asked_on_click():
    at = run_page("views/ask.py", recording="night_intrusion")
    at.button(key="starter_0").click().run()
    assert not at.exception
    question = common.STARTERS["night_intrusion"][0]
    assert at.chat_message[0].markdown[0].value == common.plain(question)


def test_history_is_kept_per_recording():
    at = run_page("views/ask.py", recording="night_intrusion")
    at.chat_input[0].set_value("When did the blue truck come?").run()
    at.selectbox(key="recording").set_value("normal_day").run()
    assert len(at.chat_message) == 0


def test_markdown_in_untrusted_text_is_shown_not_rendered():
    assert common.plain("![x](http://evil)") == r"\!\[x\]\(http://evil\)"


def test_secrets_reach_the_environment(monkeypatch):
    import os

    common.copy_secrets({"GEMINI_API_KEY": "abc", "OTHER": "no"})
    assert os.environ["GEMINI_API_KEY"] == "abc"
    assert "OTHER" not in os.environ


def _truck_frame() -> int:
    with common.day_index() as index:
        return index.search("truck")[0]["frame_id"]


def test_timeline_search_for_truck_lists_truck_frames():
    at = run_page("views/timeline.py")
    at.text_input(key="timeline_q").set_value("truck").run()
    assert not at.exception
    assert "truck" in texts(at).lower()
    assert any("matching frames" in m.value for m in at.markdown)


def test_a_question_in_the_search_box_points_to_the_agent():
    at = run_page("views/timeline.py")
    at.text_input(key="timeline_q").set_value("when did the truck come?").run()
    assert any("Ask the agent" in i.value for i in at.info)


def test_clicking_a_frame_shows_caption_detections_and_telemetry():
    at = run_page("views/timeline.py", timeline_frame=_truck_frame())
    assert not at.exception
    text = texts(at)
    assert "Detections" in text and "Battery" in text
    assert "truck" in text.lower()


def test_entities_tab_shows_the_returning_blue_car():
    at = run_page("views/timeline.py")
    text = texts(at)
    assert "V-001" in text and "3 visits" in text


def test_timeline_works_for_a_text_scenario():
    at = run_page("views/timeline.py", timeline_recording="night_intrusion")
    assert not at.exception


def test_a_missing_cache_entry_falls_back_to_ask(tmp_path, monkeypatch):
    from app import cache

    monkeypatch.setattr(cache, "CACHE", tmp_path / "none.json")
    cache.load.cache_clear()
    at = run_page("views/ask.py", recording="night_intrusion")
    at.button(key="starter_0").click().run()
    cache.load.cache_clear()
    assert not at.exception
    assert any("Template answer" in c.value for c in at.chat_message[1].caption)


def test_a_cached_starter_answer_is_instant_and_says_so(tmp_path, monkeypatch):
    from agent.qa import Answer
    from app import cache

    monkeypatch.setattr(cache, "CACHE", tmp_path / "answers.json")
    question = common.STARTERS["video_day"][1]
    reply = Answer(
        answer="One stored reply.", citations=[], no_evidence=True, mode="agent", provider="gemini"
    )
    cache.save({f"video_day::{question}": reply}, {}, {})
    cache.load.cache_clear()
    at = run_page("views/ask.py", recording="video_day")
    at.button(key="starter_1").click().run()
    cache.load.cache_clear()
    assert not at.exception
    assert any("One stored reply." in m.value for m in at.chat_message[1].markdown)
    assert any("from the cache" in c.value for c in at.chat_message[1].caption)


def test_video_day_is_the_default_recording_on_ask():
    at = run_page("views/ask.py")
    assert at.selectbox(key="recording").value == "video_day"


def test_pasting_a_scenario_shows_its_alerts():
    at = run_page("views/scenarios.py")
    at.radio(key="scenario_source").set_value("Paste your own").run()
    at.text_area(key="pasted").set_value(
        "zone: main_gate\n23:58 person at main gate\n23:58:04 person at main gate\n"
        "23:58:08 person at main gate\n"
    ).run()
    at.button(key="run_pasted").click().run()
    assert not at.exception
    assert int(next(m for m in at.metric if m.label == "Alerts").value) >= 1
    assert "NIGHT_PERSON" in list(at.dataframe[0].value["rule"])


def test_a_bad_paste_shows_the_problems_not_a_traceback():
    at = run_page("views/scenarios.py")
    at.radio(key="scenario_source").set_value("Paste your own").run()
    at.text_area(key="pasted").set_value("no time here").run()
    at.button(key="run_pasted").click().run()
    assert not at.exception
    assert any("line 1: no time at the start" in e.value for e in at.error)


def _player_start(at: AppTest) -> float:
    import re

    frames = at.get("iframe")
    assert len(frames) == 1
    return float(re.search(r"const START = ([^;]+);", frames[0].proto.srcdoc).group(1))


def test_the_monitor_is_one_player_with_the_day_in_it():
    # the alert feed and telemetry inside it are tested in tests/test_player.py
    at = run_page("views/monitor.py")
    assert not at.exception
    srcdoc = at.get("iframe")[0].proto.srcdoc
    assert "app/static/clips/s1.mp4" in srcdoc and "restricted area" in srcdoc
    assert _player_start(at) == 0.0


def test_a_replay_position_past_the_end_clamps_instead_of_crashing():
    at = AppTest.from_file(str(APP / "views/monitor.py"), default_timeout=30)
    at.query_params["t"] = "99999"
    at.run()
    assert not at.exception
    with common.day_index() as index:
        from app import replay

        total = replay.total_seconds(replay.spans(index.segments()))
    assert _player_start(at) == float(total)


def test_changing_recording_closes_the_frame_details():
    at = run_page("views/timeline.py", timeline_frame=_truck_frame())
    at.selectbox(key="timeline_recording").set_value("night_intrusion").run()
    assert not at.exception
    assert "timeline_frame" not in at.session_state


def test_rules_page_compiles_backtests_and_enables(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from agent.providers import Chain
    from tests.agent_fakes import FakeProvider, say
    from tests.test_compiler import GARAGE_NIGHT

    bike = GARAGE_NIGHT | {"classes": ["bicycle"], "zones": ["building_entrance"], "start": None,
                           "end": None, "days": None, "severity": "MED", "name": "Bike at door"}
    monkeypatch.setattr("app.common.chain", lambda: Chain([FakeProvider(say(bike))]))
    at = run_page("views/rule_book.py")
    at.text_input[0].input("Alert me when a bicycle is at the building entrance").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Back-test" in m.value for m in at.markdown)
    at.button[1].click().run()  # enable
    assert len(at.session_state["owner_rules"]) == 1


def test_timeline_cards_carry_the_last_caption_instead_of_a_blank():
    at = run_page("views/timeline.py")
    text = texts(at)
    assert "(caption of an earlier frame)" not in text
    assert "same scene as 08:12:00" in text
    assert "A blue car is parked" in text


def test_frame_details_show_the_caption_it_borrows():
    at = run_page("views/timeline.py", timeline_frame=4)  # uncaptioned; frame 1 describes it
    assert not at.exception
    text = texts(at)
    assert "A blue car is parked" in text
    assert "frame 1 at 08:12:00" in text


def test_a_follow_up_question_sends_the_earlier_turn_to_the_agent():
    def reply(text):
        return say({"answer": text, "citations": [{"frame_id": 1}], "no_evidence": False})

    search = use(("search_frames", {"text": "blue truck"}))
    fake = FakeProvider(search, reply("At 23:58."), search, reply("It was blue."))
    at = run_page("views/ask.py", recording="night_intrusion", chain=Chain([fake]))
    at.chat_input[0].set_value("When did the blue truck come?").run()
    at.chat_input[0].set_value("What colour was it?").run()
    assert not at.exception
    follow_up = fake.calls[2][1][0]["text"]
    assert "When did the blue truck come?" in follow_up and "At 23:58." in follow_up
    assert follow_up.rstrip().endswith("What colour was it?")


def test_the_how_it_works_page_walks_through_one_frame_and_scaling():
    at = run_page("views/about.py")
    assert not at.exception
    assert at.title[0].value == "How it works"
    text = texts(at) + "\n" + "\n".join(s.value for s in at.subheader)
    for step in ("What happens to one frame", "Detect and track", "Rules", "Safety guard",
                 "Agent", "How it scales", "Feature spec", "Evaluation"):
        assert step in text, step
    tables = "\n".join(str(t.value) for t in at.table) if at.table else ""
    assert "Live monitor" in text + tables


def test_the_monitor_explains_each_segment_button():
    at = run_page("views/monitor.py")
    assert not at.exception
    key = texts(at)
    assert "s1" in key and "08:12" in key
    assert "s9" in key and "Replayed footage of s1" in key
    srcdoc = at.get("iframe")[0].proto.srcdoc
    assert "b.title = s.label" in srcdoc


def test_the_timeline_explains_vehicle_and_person_ids():
    at = run_page("views/timeline.py")
    assert not at.exception
    key = texts(at)
    assert "V-" in key and "P-" in key and "returns" in key
