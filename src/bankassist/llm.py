"""Talk to the local model through an OpenAI-compatible chat endpoint.

Only the request and response shapes that the OpenAI chat-completions format
defines are used, so the same code works against Ollama or vLLM. The address
must be on this machine: any other host is refused before a request is made.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from bankassist import config

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class NotLocal(RuntimeError):
    """The configured model address is not on this machine."""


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


class LocalLlm:
    def __init__(
        self,
        base_url: str = config.LLM_BASE_URL,
        model: str = config.LLM_MODEL,
        reasoning_effort: str = config.LLM_REASONING_EFFORT,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        if urlparse(base_url).hostname not in LOCAL_HOSTS:
            raise NotLocal(f"{base_url} is not on this machine; hosted model APIs are not allowed")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.http = http or httpx.AsyncClient()

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout_s: float
    ) -> LlmReply:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "seed": 7,
            "max_tokens": 600,
        }
        if tools:
            body["tools"] = tools
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        response = await self.http.post(self.url, json=body, timeout=timeout_s)
        response.raise_for_status()
        payload = response.json()
        message = payload["choices"][0]["message"]
        usage = payload.get("usage") or {}
        return LlmReply(
            message=message,
            content=message.get("content") or "",
            tool_calls=[_tool_call(raw) for raw in message.get("tool_calls") or []],
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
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
