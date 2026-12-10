"""The Streamlit app, driven headless with AppTest. No test here may reach a real LLM."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.providers import Chain
from app import common
from sim.run_scenario import SCENARIO_DIR, load_scenario
from tests.agent_fakes import FakeProvider, say, use

APP = Path(__file__).resolve().parents[1] / "app"
SCENARIOS = sorted(p.name for p in SCENARIO_DIR.iterdir() if p.is_dir())
KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY")


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    # set to empty rather than delete, so that .env cannot fill them back in
    for key in KEYS:
        monkeypatch.setenv(key, "")


def run_page(relative: str, **state) -> AppTest:
    at = AppTest.from_file(str(APP / relative), default_timeout=30)
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def texts(at: AppTest) -> str:
    parts = [*at.markdown, *at.warning, *at.info, *at.success, *at.caption, *at.error]
    return "\n".join(str(p.value) for p in parts)


@pytest.mark.parametrize("page", ["views/about.py", "views/scenarios.py", "views/ask.py"])
def test_every_page_opens_from_the_home_entrypoint(page):
    at = run_page("Home.py")
    assert not at.exception
    at.switch_page(page).run()
    assert not at.exception


@pytest.mark.parametrize("page", ["views/about.py", "views/scenarios.py", "views/ask.py"])
def test_missing_keys_show_the_degraded_badge(page):
    at = run_page(page)
    assert not at.exception
    assert any("Degraded mode" in w.value for w in at.warning)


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
    assert at.chat_message[0].markdown[0].value == common.plain(common.STARTERS[0])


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
