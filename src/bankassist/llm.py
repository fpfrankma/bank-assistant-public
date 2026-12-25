"""Talk to the local model through an OpenAI-compatible chat endpoint.

Only the request and response shapes that the OpenAI chat-completions format
defines are used, so the same code works against Ollama or vLLM. The address
must be on this machine: any other host is refused before a request is made.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from bankassist import config
from bankassist.local_only import NotLocal, require_local  # noqa: F401  (NotLocal is part of this file's interface)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None if the model's JSON could not be parsed


@dataclass(frozen=True)
class LlmReply:
    message: dict[str, Any]  # the assistant message, to append to the conversation as is
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    first_token_s: float | None = None  # seconds from sending the request to the first piece of the reply
    total_s: float = 0.0
    cut: bool = False  # the reply was stopped at the token limit, so its end is missing


class ModelError(Exception):
    """The model server answered with an error inside the stream instead of a reply."""


class LocalLlm:
    def __init__(
        self,
        base_url: str = config.LLM_BASE_URL,
        model: str = config.LLM_MODEL,
        reasoning_effort: str = config.LLM_REASONING_EFFORT,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.url = require_local(base_url).rstrip("/") + "/chat/completions"
        self.model = model
        self.reasoning_effort = reasoning_effort
        # trust_env=False: a proxy set in the environment (HTTP_PROXY and the like) must not carry a local request elsewhere.
        self.http = http or httpx.AsyncClient(trust_env=False)

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout_s: float
    ) -> LlmReply:
        """One model call. The reply is streamed so the time to its first token can be measured."""
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "seed": 7,
            "max_tokens": 600,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            body["tools"] = tools
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        started = time.monotonic()
        first_token_s: float | None = None
        content, calls, usage, cut = "", {}, {}, False
        async with self.http.stream("POST", self.url, json=body, timeout=timeout_s) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                chunk = json.loads(line[len("data: "):])
                if chunk.get("error"):
                    raise ModelError(str(chunk["error"])[:300])
                usage = chunk.get("usage") or usage
                for choice in chunk.get("choices", []):
                    delta = choice.get("delta", {})
                    cut = cut or choice.get("finish_reason") == "length"
                    if first_token_s is None and (delta.get("content") or delta.get("tool_calls")):
                        first_token_s = time.monotonic() - started
                    content += delta.get("content") or ""
                    for piece in delta.get("tool_calls") or []:  # a server may send a call in several pieces
                        call = calls.setdefault(piece.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
                        call["id"] = piece.get("id") or call["id"]
                        call["name"] += piece.get("function", {}).get("name") or ""
                        call["arguments"] += piece.get("function", {}).get("arguments") or ""
        ordered = [calls[index] for index in sorted(calls)]
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if ordered:
            message["tool_calls"] = [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                for c in ordered
            ]
        return LlmReply(
            message=message,
            content=content,
            tool_calls=[_tool_call(raw) for raw in message.get("tool_calls", [])],
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            first_token_s=first_token_s,
            total_s=time.monotonic() - started,
            cut=cut,
        )


def _tool_call(raw: dict[str, Any]) -> ToolCall:
    function = raw["function"]
    arguments = function.get("arguments")
    if isinstance(arguments, str):  # the OpenAI format sends arguments as JSON text
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            arguments = None
    if not isinstance(arguments, dict):
        arguments = None
    return ToolCall(raw.get("id", ""), function["name"], arguments)
