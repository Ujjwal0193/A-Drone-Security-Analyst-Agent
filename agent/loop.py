"""The tool-calling loop: at most MAX_TOOL_CALLS read-only tool calls, then one JSON reply."""

from collections.abc import Callable

from pydantic import BaseModel

from agent.prompts import extract_json, repair_request
from agent.providers import Chain, Reply
from agent.tools import TOOL_SPECS, Toolbox, tool_result_text

MAX_TOOL_CALLS = 5


class AgentError(RuntimeError):
    """The model never produced a usable reply; the caller must use its template."""


class Outcome(BaseModel):
    value: BaseModel
    provider: str
    tool_calls: list[dict]


def run[Model: BaseModel](
    chain: Chain,
    system: str,
    request: str,
    schema: type[Model],
    toolbox: Toolbox | None = None,
    check: Callable[[Model], str | None] | None = None,
) -> Outcome:
    """Raises NoProvider or AgentError. `check` returns an error message to request a retry."""
    messages: list[dict] = [{"role": "user", "text": request}]
    specs = TOOL_SPECS if toolbox else []
    trace: list[dict] = []
    repaired = False
    for _ in range(MAX_TOOL_CALLS + 3):
        reply: Reply = chain.complete(system, messages, specs)
        messages.append(
            {
                "role": "assistant",
                "text": reply.text,
                "tool_calls": [c.model_dump() for c in reply.tool_calls],
                "provider": reply.provider,
            }
        )
        if reply.tool_calls and toolbox:
            results = []
            for call in reply.tool_calls:
                if len(trace) < MAX_TOOL_CALLS:
                    result = toolbox.call(call.name, call.args)
                    trace.append({"name": call.name, "args": call.args})
                else:
                    result = {"error": "tool budget used up; answer now with the JSON object"}
                results.append(
                    {"id": call.id, "name": call.name, "content": tool_result_text(result)}
                )
            messages.append({"role": "tool", "results": results})
            continue
        try:
            value = schema.model_validate_json(extract_json(reply.text))
            problem = check(value) if check else None
        except ValueError as exc:  # includes pydantic's ValidationError
            value, problem = None, str(exc)
        if problem is None:
            return Outcome(value=value, provider=reply.provider, tool_calls=trace)
        if repaired:
            raise AgentError(problem)
        repaired = True
        messages.append({"role": "user", "text": repair_request(problem)})
    raise AgentError("no final answer within the step limit")
