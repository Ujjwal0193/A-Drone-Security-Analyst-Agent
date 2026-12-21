from agent.providers import Chain
from agent.qa import ask
from tests.agent_fakes import FakeProvider, say, use

SEARCH = ("search_frames", {"text": "blue truck"})


def agent(*script):
    return Chain([FakeProvider(*script)], sleep=lambda s: None)


def answer(text, *frames, no_evidence=False):
    return say(
        {
            "answer": text,
            "citations": [{"frame_id": f} for f in frames],
            "no_evidence": no_evidence,
        }
    )


def test_answer_keeps_only_citations_the_tools_returned(scenario):
    _, box = scenario("night_intrusion")
    result = ask(
        "When did the blue truck come?", agent(use(SEARCH), answer("At 23:58.", 1, 999)), box
    )
    assert [c.frame_id for c in result.citations] == [1]
    assert result.citations[0].ts == "2026-12-10T23:58:00"
    assert result.mode == "agent" and result.tool_calls[0]["name"] == "search_frames"


def test_an_uncited_answer_is_retried_then_replaced_by_the_template(scenario):
    _, box = scenario("night_intrusion")
    llm = agent(use(SEARCH), answer("Trust me.", 999), answer("Really.", 998))
    result = ask("When did the blue truck come?", llm, box)
    assert result.mode == "template" and result.citations
    assert "Trust me" not in result.answer


def test_invalid_json_gets_one_repair_attempt(scenario):
    _, box = scenario("night_intrusion")
    llm = agent(use(SEARCH), say("not json"), answer("At 23:58.", 1))
    assert ask("blue truck?", llm, box).mode == "agent"


def test_no_evidence_answers_carry_no_citations(scenario):
    _, box = scenario("night_intrusion")
    llm = agent(
        use(("count_objects", {"cls": "bus"})), answer("No evidence of a bus.", 1, no_evidence=True)
    )
    result = ask("Was there a red bus?", llm, box)
    assert result.no_evidence and result.citations == []


def test_tool_calls_are_capped_at_five(scenario):
    _, box = scenario("night_intrusion")
    six = use(*[SEARCH] * 6)
    result = ask("blue truck?", agent(six, answer("At 23:58.", 1)), box)
    assert len(result.tool_calls) == 5


def test_template_mode_without_keys_still_cites_frames(scenario):
    _, box = scenario("night_intrusion")
    result = ask("When did the blue truck come?", Chain([]), box)
    assert result.mode == "template" and result.degraded
    assert result.citations and "23:58" in result.answer


def test_template_mode_says_no_evidence_for_absent_objects(scenario):
    _, box = scenario("night_intrusion")
    result = ask("Was there a red bus?", Chain([]), box)
    assert result.no_evidence and result.citations == []


def test_template_mode_lists_objects_for_a_general_question(scenario):
    _, box = scenario("night_intrusion")
    result = ask("What objects were in the video?", Chain([]), box)
    assert "truck" in result.answer and "person" in result.answer and result.citations


def test_a_time_that_no_tool_returned_is_rejected(scenario):
    _, box = scenario("night_intrusion")
    events = use(("query_events", {"cls": "person"}))
    llm = agent(events, answer("Left at 00:32.", 66), answer("Last seen at 00:02:20.", 66))
    result = ask("When did the person leave?", llm, box)
    assert result.answer == "Last seen at 00:02:20." and result.mode == "agent"


def test_short_and_iso_forms_of_a_returned_time_are_accepted(scenario):
    _, box = scenario("night_intrusion")
    events = use(("query_events", {"cls": "person"}))
    llm = agent(events, answer("From 00:01 (2026-12-11T00:01:00).", 46))
    assert ask("When did the person come?", llm, box).mode == "agent"


def test_template_alert_question_lists_alerts_not_objects(scenario):
    _, box = scenario("night_intrusion")
    result = ask("What alerts were raised tonight?", Chain([]), box)
    assert "NIGHT_PERSON" in result.answer and "LOITER" in result.answer
    assert "Objects seen" not in result.answer
    assert result.citations and not result.no_evidence


def test_template_alert_question_without_alerts_says_so(scenario):
    _, box = scenario("normal_day")
    result = ask("Were any alerts raised?", Chain([]), box)
    assert result.answer == "No alerts were raised in this recording."


# follow-up questions: the last turns go along as context, the evidence rules stay the same


def test_a_follow_up_carries_the_earlier_turns_to_the_model(scenario):
    _, box = scenario("night_intrusion")
    fake = FakeProvider(use(SEARCH), answer("It was blue.", 1))
    earlier = [("When did the truck come?", "At 23:58 (frame 1).")]
    result = ask("What colour was it?", Chain([fake], sleep=lambda s: None), box, earlier=earlier)
    first_request = fake.calls[0][1][0]["text"]
    assert "When did the truck come?" in first_request and "At 23:58 (frame 1)." in first_request
    assert first_request.rstrip().endswith("What colour was it?")
    assert result.mode == "agent" and [c.frame_id for c in result.citations] == [1]


def test_only_the_last_turns_are_sent(scenario):
    _, box = scenario("night_intrusion")
    fake = FakeProvider(use(SEARCH), answer("Blue.", 1))
    earlier = [(f"question {i}?", f"answer {i}.") for i in range(5)]
    ask("And then?", Chain([fake], sleep=lambda s: None), box, earlier=earlier)
    request = fake.calls[0][1][0]["text"]
    assert "question 4?" in request and "question 3?" in request
    assert "question 2?" not in request


def test_a_time_repeated_from_the_earlier_answer_is_not_called_invented(scenario):
    _, box = scenario("night_intrusion")
    llm = agent(answer("As said, it came at 23:58.", no_evidence=True))
    earlier = [("When did the truck come?", "At 23:58.")]
    result = ask("Remind me when?", llm, box, earlier=earlier)
    assert result.mode == "agent"


def test_without_earlier_turns_the_request_is_just_the_question(scenario):
    _, box = scenario("night_intrusion")
    fake = FakeProvider(use(SEARCH), answer("At 23:58.", 1))
    ask("When did the blue truck come?", Chain([fake], sleep=lambda s: None), box)
    assert fake.calls[0][1][0]["text"] == "When did the blue truck come?"


def test_without_a_model_a_vague_follow_up_uses_the_earlier_question_keywords(scenario):
    _, box = scenario("night_intrusion")
    earlier = [("When did the blue truck come?", "blue truck: 1 frames, first at 23:58.")]
    result = ask("And what time did it leave?", Chain([]), box, earlier=earlier)
    assert result.mode == "template"
    assert "blue truck" in result.answer and result.citations
