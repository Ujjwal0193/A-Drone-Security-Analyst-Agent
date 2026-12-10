import json
from types import SimpleNamespace

import httpx
import pytest

from agent import providers
from agent.providers import Chain, GroqProvider, NoProvider
from tests.agent_fakes import FakeProvider, HttpError, say

MESSAGES = [{"role": "user", "text": "hi"}]


def chain(*providers, **kw):
    kw.setdefault("sleep", lambda s: None)
    return Chain(list(providers), **kw)


def test_first_provider_serves_and_status_is_live():
    c = chain(FakeProvider(say("ok")))
    assert c.complete("s", MESSAGES, []).text == "ok"
    assert c.status == "live" and c.requests == 1


def test_rate_limit_falls_through_to_the_next_provider_and_stays_benched():
    first = FakeProvider(HttpError(429), name="gemini")
    second = FakeProvider(say("a"), say("b"), name="groq")
    c = chain(first, second)
    assert c.complete("s", MESSAGES, []).text == "a"
    assert c.complete("s2", MESSAGES, []).text == "b"
    assert len(first.calls) == 1 and c.status == "fallback"


def test_a_server_error_is_retried_once():
    p = FakeProvider(HttpError(503), say("ok"))
    assert chain(p).complete("s", MESSAGES, []).text == "ok"


def test_all_providers_down_means_degraded():
    c = chain(FakeProvider(HttpError(429)))
    with pytest.raises(NoProvider):
        c.complete("s", MESSAGES, [])
    assert c.status == "degraded"


def test_no_providers_is_degraded_from_the_start():
    c = chain()
    assert c.status == "degraded"
    with pytest.raises(NoProvider):
        c.complete("s", MESSAGES, [])


def test_request_cap_is_enforced():
    c = chain(FakeProvider(say("a"), say("b")), cap=1)
    c.complete("s", MESSAGES, [])
    with pytest.raises(NoProvider):
        c.complete("other", MESSAGES, [])


def test_same_prompt_is_served_from_the_cache_across_sessions(tmp_path):
    path = tmp_path / "cache.json"
    p = FakeProvider(say("a"))
    chain(p, cache_path=path).complete("s", MESSAGES, [])
    again = chain(FakeProvider(), cache_path=path)
    assert again.complete("s", MESSAGES, []).text == "a"
    assert again.requests == 0


class GroqRejects(Exception):
    """Shape of groq.BadRequestError when the model calls a tool that was not declared."""

    status_code = 400

    def __init__(self, failed_generation):
        super().__init__("tool_use_failed")
        self.body = {"error": {"code": "tool_use_failed", "failed_generation": failed_generation}}


def groq_that_raises(exc):
    def create(**request):
        raise exc

    provider = GroqProvider.__new__(GroqProvider)
    provider.model = "m"
    completions = SimpleNamespace(create=create)
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return provider


def test_groq_answer_sent_as_a_pseudo_tool_call_is_recovered():
    exc = GroqRejects('{"name": "JSON", "arguments": {"answer": "No"}}')
    reply = groq_that_raises(exc).complete("s", MESSAGES, [{"name": "count_objects"}])
    assert reply.text == '{"answer": "No"}' and not reply.tool_calls


@pytest.mark.parametrize("generation", ["garbage", '{"name": "count_objects", "arguments": 3}'])
def test_other_groq_rejections_are_still_errors(generation):
    with pytest.raises(GroqRejects):
        groq_that_raises(GroqRejects(generation)).complete(
            "s", MESSAGES, [{"name": "count_objects"}]
        )


def test_live_requests_are_paced_to_stay_under_the_free_rate_limit():
    now, waits = [100.0], []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    c = chain(FakeProvider(say("a"), say("b")), min_interval=5, sleep=sleep, clock=lambda: now[0])
    c.complete("s", MESSAGES, [])
    now[0] += 2
    c.complete("other", MESSAGES, [])
    assert waits == [3]


def stub_factories(monkeypatch):
    def factory(kind):
        return lambda key, model: SimpleNamespace(name=f"{kind}:{model}", model=model)

    monkeypatch.setattr(providers, "GeminiProvider", factory("gemini"))
    monkeypatch.setattr(providers, "GroqProvider", factory("groq"))
    monkeypatch.setattr(providers, "MistralProvider", factory("mistral"))
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "y")
    monkeypatch.setenv("MISTRAL_API_KEY", "z")
    monkeypatch.delenv("MISTRAL_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)


def test_each_key_gives_two_models_each_with_its_own_quota(monkeypatch):
    stub_factories(monkeypatch)
    names = [p.name for p in providers.from_env(cache_path=None).providers]
    assert names == [
        "gemini:gemini-3.5-flash-lite",
        "gemini:gemini-3.5-flash",
        "groq:openai/gpt-oss-120b",
        "groq:openai/gpt-oss-20b",
        "mistral:mistral-small-latest",
    ]


def test_models_can_be_overridden_with_a_comma_list(monkeypatch):
    stub_factories(monkeypatch)
    monkeypatch.setenv("GEMINI_MODEL", "a, b")
    monkeypatch.setenv("GROQ_MODEL", "c")
    names = [p.name for p in providers.from_env(cache_path=None).providers]
    assert names == ["gemini:a", "gemini:b", "groq:c", "mistral:mistral-small-latest"]


def test_a_thought_signature_is_only_returned_to_the_model_that_made_it():
    from google.genai import types

    gemini = providers.GeminiProvider.__new__(providers.GeminiProvider)
    gemini.name, gemini._types = "gemini:b", types
    call = {"id": "1", "name": "get_frame", "args": {}, "signature": "c2ln"}

    def signature_for(source):
        history = [{"role": "assistant", "text": "", "tool_calls": [call], "provider": source}]
        return gemini._contents(history)[0].parts[0].thought_signature

    assert signature_for("gemini:b") == b"sig"
    assert signature_for("gemini:a") == b"skip_thought_signature_validator"


def test_reasoning_blocks_are_removed_from_a_groq_reply():
    message = SimpleNamespace(content='<think>{"x": 1}</think>\n{"answer": "No"}', tool_calls=None)
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
    provider = GroqProvider.__new__(GroqProvider)
    provider.model = "m"
    completions = SimpleNamespace(create=lambda **request: response)
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    assert provider.complete("s", MESSAGES, []).text == '{"answer": "No"}'


def mistral_with(handler):
    provider = providers.MistralProvider("k", "m")
    provider._client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://example.test/v1"
    )
    return provider


def test_mistral_gets_tool_ids_it_accepts_even_for_another_models_history():
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        call = {
            "id": "abc123XYZ",
            "function": {"name": "get_frame", "arguments": '{"frame_id": 1}'},
        }
        message = {"content": None, "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    history = [
        *MESSAGES,
        {
            "role": "assistant",
            "text": "",
            "tool_calls": [{"id": "call_1_0", "name": "count_objects", "args": {}}],
        },
        {"role": "tool", "results": [{"id": "call_1_0", "name": "count_objects", "content": "{}"}]},
    ]
    reply = mistral_with(handler).complete("sys", history, [{"name": "get_frame"}])
    assert reply.tool_calls[0].name == "get_frame" and reply.tool_calls[0].args == {"frame_id": 1}
    asked = sent["messages"][2]["tool_calls"][0]["id"]
    assert len(asked) == 9 and asked.isalnum()
    assert sent["messages"][3]["tool_call_id"] == asked
    assert sent["tools"][0]["function"]["name"] == "get_frame"


def test_mistral_text_may_arrive_in_chunks_with_reasoning():
    content = [
        {"type": "thinking", "thinking": [{"type": "text", "text": "{}"}]},
        {"type": "text", "text": '{"answer": "No"}'},
    ]
    response = httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    reply = mistral_with(lambda request: response).complete("s", MESSAGES, [])
    assert reply.text == '{"answer": "No"}'


def test_a_mistral_rate_limit_falls_through_the_chain():
    limited = mistral_with(lambda request: httpx.Response(429, json={"message": "slow down"}))
    c = chain(limited, FakeProvider(say("ok")))
    assert c.complete("s", MESSAGES, []).text == "ok"
    assert c.requests == 2  # no retry on a rate limit


@pytest.mark.parametrize("status", [401, 402, 403])
def test_a_provider_that_refuses_the_account_is_not_asked_again(status):
    now = [0.0]
    refused = FakeProvider(HttpError(status), name="mistral")
    other = FakeProvider(say("a"), say("b"), name="groq")
    c = chain(refused, other, clock=lambda: now[0])
    c.complete("s", MESSAGES, [])
    now[0] += 3600
    c.complete("later", MESSAGES, [])
    assert len(refused.calls) == 1
