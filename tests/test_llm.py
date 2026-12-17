"""The model client: local only, and the OpenAI chat format in and out."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from bankassist.llm import LocalLlm, NotLocal


def client_answering(payload: dict, seen: list[dict]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def reply_with(message: dict) -> dict:
    return {"choices": [{"message": message}], "usage": {"prompt_tokens": 120, "completion_tokens": 9}}


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "http://192.0.2.10:11434/v1", "https://example.com/v1"])
def test_an_address_that_is_not_this_machine_is_refused(url: str) -> None:
    with pytest.raises(NotLocal):
        LocalLlm(base_url=url)


def test_tool_calls_are_parsed_from_the_openai_shape() -> None:
    seen: list[dict] = []
    message = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": "find_bank", "arguments": "{\"name\":\"Johnson Bank\"}"}},
        {"id": "call_2", "type": "function", "function": {"name": "get_metric", "arguments": "{not json"}},
    ]}
    llm = LocalLlm(base_url="http://127.0.0.1:11434/v1", model="m", http=client_answering(reply_with(message), seen))
    reply = asyncio.run(llm.chat([{"role": "user", "content": "hi"}], [{"type": "function"}], timeout_s=5))
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [
        ("call_1", "find_bank", {"name": "Johnson Bank"}),
        ("call_2", "get_metric", None),
    ]
    assert (reply.prompt_tokens, reply.completion_tokens) == (120, 9)
    assert seen[0]["model"] == "m" and seen[0]["temperature"] == 0 and seen[0]["reasoning_effort"] == "none"


def test_reasoning_effort_can_be_left_out_for_a_server_that_rejects_it() -> None:
    seen: list[dict] = []
    http = client_answering(reply_with({"role": "assistant", "content": "ready"}), seen)
    llm = LocalLlm(base_url="http://localhost:8000/v1", model="m", reasoning_effort="", http=http)
    reply = asyncio.run(llm.chat([{"role": "user", "content": "hi"}], [], timeout_s=5))
    assert reply.content == "ready" and reply.tool_calls == []
    assert "reasoning_effort" not in seen[0] and "tools" not in seen[0]
