"""Fake LLM provider: replays a script of replies (or raises scripted errors)."""

import json

from agent.providers import Reply, ToolCall


class FakeProvider:
    def __init__(self, *script, name="fake"):
        self.name = name
        self.model = "fake-model"
        self.script = list(script)
        self.calls = []

    def complete(self, system, messages, tools):
        self.calls.append((system, [dict(m) for m in messages], tools))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def say(data) -> Reply:
    return Reply(text=data if isinstance(data, str) else json.dumps(data))


def use(*calls) -> Reply:
    return Reply(
        tool_calls=[ToolCall(id=f"c{i}", name=n, args=a) for i, (n, a) in enumerate(calls)]
    )


class HttpError(Exception):
    def __init__(self, status_code, message="boom"):
        super().__init__(message)
        self.status_code = status_code
