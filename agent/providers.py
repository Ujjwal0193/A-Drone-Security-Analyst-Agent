"""LLM provider chain: Gemini -> Groq -> Mistral -> none (template mode). Plan §3, §6.5.

Messages are kept in one neutral format and converted per provider:
  {"role": "user", "text": ...}
  {"role": "assistant", "text": ..., "tool_calls": [ToolCall as dict], "provider": ...}
  {"role": "tool", "results": [{"id", "name", "content": <json str>}]}
"""

import base64
import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = ROOT / "data" / "cache" / "llm.json"
# Tried in this order. Free quotas are set per model, so each one is a separate rung.
# Flash-Lite has the largest free daily quota. Override with a comma list in
# GEMINI_MODEL / GROQ_MODEL.
GEMINI_MODELS = "gemini-3.5-flash-lite,gemini-3.5-flash"
GROQ_MODELS = "openai/gpt-oss-120b,openai/gpt-oss-20b"
MISTRAL_MODELS = "mistral-small-latest"
MISTRAL_URL = "https://api.mistral.ai/v1"
_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)
COOLDOWN_S = 60.0
REFUSED = (401, 402, 403)  # bad key or no access: waiting will not help
TIMEOUT_S = 30.0
# Google's documented placeholder for function calls that another model produced.
_NO_SIGNATURE = b"skip_thought_signature_validator"


class ToolCall(BaseModel):
    id: str
    name: str
    args: dict = Field(default_factory=dict)
    signature: str | None = None  # Gemini thought signature, base64


class Reply(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    provider: str = ""


class NoProvider(RuntimeError):
    """No LLM could answer; the caller must use its template."""


def _status_of(exc: Exception) -> int | None:
    for name in ("status_code", "code"):
        value = getattr(exc, name, None)
        if isinstance(value, int):
            return value
    return None


def _is_transient(exc: Exception) -> bool:
    status = _status_of(exc)
    if status is None:
        return any(word in type(exc).__name__ for word in ("Timeout", "Connect", "Protocol"))
    # gpt-oss sometimes emits a malformed tool call, which Groq reports as a 400
    return status >= 500 or (status == 400 and "tool_use_failed" in str(exc))


class Chain:
    def __init__(
        self,
        providers: list,
        cap: int = 30,
        cache_path: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        min_interval: float = 0.0,  # seconds between live requests
    ):
        self.providers = providers
        self.cap = cap
        self.requests = 0  # live requests made this session, retries included
        self.status = "live" if providers else "degraded"
        self.last_error = ""
        self._sleep = sleep
        self._clock = clock
        self._benched: dict[str, float] = {}
        self._min_interval = min_interval
        self._last_request: float | None = None
        self._cache_path = cache_path
        self._cache: dict[str, dict] = {}
        if cache_path and cache_path.exists():
            try:
                self._cache = json.loads(cache_path.read_text())
            except (OSError, ValueError):
                log.warning("ignoring unreadable LLM cache %s", cache_path)

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        key = self._key(system, messages, tools)
        if key in self._cache:
            return Reply.model_validate(self._cache[key])
        for position, provider in enumerate(self.providers):
            if self._benched.get(provider.name, 0) > self._clock():
                continue
            reply = self._try(provider, system, messages, tools)
            if reply is None:
                continue
            reply.provider = provider.name
            self.status = "live" if position == 0 else "fallback"
            self._remember(key, reply)
            return reply
        self.status = "degraded"
        raise NoProvider(self.last_error or "no LLM provider is configured")

    def _try(self, provider, system, messages, tools) -> Reply | None:
        for attempt in (1, 2):
            if self.requests >= self.cap:
                self.last_error = f"session request cap of {self.cap} reached"
                return None
            self._pace()
            self.requests += 1
            try:
                return provider.complete(system, messages, tools)
            except Exception as exc:  # any provider failure moves down the chain
                self.last_error = f"{provider.name}: {type(exc).__name__}: {str(exc)[:200]}"
                log.warning("LLM call failed: %s", self.last_error)
                if attempt == 1 and _is_transient(exc):
                    self._sleep(2.0)
                    continue
                wait = float("inf") if _status_of(exc) in REFUSED else COOLDOWN_S
                self._benched[provider.name] = self._clock() + wait
                return None
        return None

    def _pace(self) -> None:
        if self._min_interval and self._last_request is not None:
            wait = self._last_request + self._min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    def _key(self, system, messages, tools) -> str:
        clean = [{k: v for k, v in m.items() if k != "provider"} for m in messages]
        blob = json.dumps([system, clean, tools], sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()

    def _remember(self, key: str, reply: Reply) -> None:
        self._cache[key] = reply.model_dump()
        if not self._cache_path:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._cache_path.write_text(json.dumps(self._cache))
        except OSError:
            log.warning("could not write the LLM cache", exc_info=True)


class GeminiProvider:
    def __init__(self, api_key: str, model: str):
        from google import genai
        from google.genai import types

        self._types = types
        self.model = model
        self.name = f"gemini:{model}"
        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=int(TIMEOUT_S * 1000))
        )

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        types = self._types
        declarations = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["parameters"],
            )
            for t in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.2,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        )
        response = self._client.models.generate_content(
            model=self.model, contents=self._contents(messages), config=config
        )
        candidate = response.candidates[0] if response.candidates else None
        parts = (candidate.content.parts or []) if candidate and candidate.content else []
        reply = Reply()
        for i, part in enumerate(parts):
            if part.function_call:
                signature = part.thought_signature
                reply.tool_calls.append(
                    ToolCall(
                        id=part.function_call.id or f"call_{len(messages)}_{i}",
                        name=part.function_call.name,
                        args=dict(part.function_call.args or {}),
                        signature=base64.b64encode(signature).decode() if signature else None,
                    )
                )
            elif part.text and not part.thought:
                reply.text += part.text
        return reply

    def _contents(self, messages: list[dict]) -> list:
        types = self._types
        contents = []
        for m in messages:
            if m["role"] == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=m["text"])]))
            elif m["role"] == "assistant":
                parts = [types.Part(text=m["text"])] if m.get("text") else []
                for call in m.get("tool_calls", []):
                    own = m.get("provider") == self.name
                    signature = call.get("signature") if own else None
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(name=call["name"], args=call["args"]),
                            thought_signature=(
                                base64.b64decode(signature) if signature else _NO_SIGNATURE
                            ),
                        )
                    )
                contents.append(types.Content(role="model", parts=parts))
            else:
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_function_response(
                                name=r["name"], response={"result": json.loads(r["content"])}
                            )
                            for r in m["results"]
                        ],
                    )
                )
        return contents


class GroqProvider:
    def __init__(self, api_key: str, model: str):
        import groq

        self.model = model
        self.name = f"groq:{model}"
        # retries are counted by Chain, not hidden inside the SDK
        self._client = groq.Groq(api_key=api_key, max_retries=0, timeout=TIMEOUT_S)

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        request = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, *self._messages(messages)],
        }
        if tools:
            request["tools"] = [{"type": "function", "function": t} for t in tools]
        try:
            response = self._client.chat.completions.create(**request)
        except Exception as exc:
            answer = _answer_in_rejection(exc, {t["name"] for t in tools})
            if answer is None:
                raise
            return Reply(text=answer)
        message = response.choices[0].message
        calls = []
        for call in message.tool_calls or []:
            try:
                args = json.loads(call.function.arguments or "{}")
            except ValueError:
                args = {}
            calls.append(ToolCall(id=call.id, name=call.function.name, args=args or {}))
        text = _THINKING.sub("", message.content or "").strip()
        return Reply(text=text, tool_calls=calls)

    def _messages(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                item = {"role": "assistant", "content": m.get("text") or ""}
                if m.get("tool_calls"):
                    item["tool_calls"] = [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                        }
                        for c in m["tool_calls"]
                    ]
                out.append(item)
            else:
                out += [
                    {"role": "tool", "tool_call_id": r["id"], "content": r["content"]}
                    for r in m["results"]
                ]
        return out


class ProviderHTTPError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(f"{status_code}: {message}")
        self.status_code = status_code


def _short_id(call_id: str) -> str:
    """Mistral only accepts 9 alphanumeric characters; other providers use longer ids."""
    return hashlib.sha256(call_id.encode()).hexdigest()[:9]


class MistralProvider:
    """Plain HTTPS: the chat endpoint is small enough that an SDK would add nothing."""

    def __init__(self, api_key: str, model: str):
        self.model = model
        self.name = f"mistral:{model}"
        self._client = httpx.Client(
            base_url=MISTRAL_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_S,
        )

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        request = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, *self._messages(messages)],
        }
        if tools:
            request["tools"] = [{"type": "function", "function": t} for t in tools]
        response = self._client.post("/chat/completions", json=request)
        if response.status_code != 200:
            raise ProviderHTTPError(response.status_code, response.text[:200])
        message = response.json()["choices"][0]["message"]
        calls = []
        for call in message.get("tool_calls") or []:
            arguments = call["function"].get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {}
            calls.append(ToolCall(id=call["id"], name=call["function"]["name"], args=arguments))
        content = message.get("content") or ""
        if isinstance(content, list):  # reasoning models answer in typed chunks
            content = "".join(c.get("text", "") for c in content if c.get("type") == "text")
        return Reply(text=content.strip(), tool_calls=calls)

    def _messages(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                item = {"role": "assistant", "content": m.get("text") or ""}
                if m.get("tool_calls"):
                    item["tool_calls"] = [
                        {
                            "id": _short_id(c["id"]),
                            "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                        }
                        for c in m["tool_calls"]
                    ]
                out.append(item)
            else:
                out += [
                    {
                        "role": "tool",
                        "name": r["name"],
                        "tool_call_id": _short_id(r["id"]),
                        "content": r["content"],
                    }
                    for r in m["results"]
                ]
        return out


def _answer_in_rejection(exc: Exception, declared: set[str]) -> str | None:
    """gpt-oss sometimes sends its final answer as a call to an undeclared tool ("JSON")."""
    try:
        call = json.loads(exc.body["error"]["failed_generation"])
        name, arguments = call["name"], call["arguments"]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if name in declared or not isinstance(arguments, dict):
        return None
    return json.dumps(arguments)


def from_env(
    cap: int = 30, cache_path: Path | None = CACHE_PATH, min_interval: float = 0.0
) -> Chain:
    """Build the chain from .env / environment. With no keys it is in degraded mode."""
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    providers = []
    for env, factory, model_env, default in (
        ("GEMINI_API_KEY", GeminiProvider, "GEMINI_MODEL", GEMINI_MODELS),
        ("GROQ_API_KEY", GroqProvider, "GROQ_MODEL", GROQ_MODELS),
        ("MISTRAL_API_KEY", MistralProvider, "MISTRAL_MODEL", MISTRAL_MODELS),
    ):
        if key := os.getenv(env):
            models = (os.getenv(model_env) or default).split(",")
            providers += [factory(key, m.strip()) for m in models if m.strip()]
    return Chain(providers, cap=cap, cache_path=cache_path, min_interval=min_interval)
