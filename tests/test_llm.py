"""The model client: local only, and the OpenAI chat format in and out."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from bankassist.llm import LocalLlm, NotLocal


def client_answering(chunks: list[dict], seen: list[dict]) -> httpx.AsyncClient:
    """A stand-in server that streams the given chunks the way an OpenAI-compatible server does."""
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        lines = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, content=lines.encode(), headers={"content-type": "text/event-stream"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def delta(**fields) -> dict:
    return {"choices": [{"index": 0, "delta": fields}]}


USAGE = {"choices": [], "usage": {"prompt_tokens": 120, "completion_tokens": 9}}


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "http://192.0.2.10:11434/v1", "https://example.com/v1"])
def test_an_address_that_is_not_this_machine_is_refused(url: str) -> None:
    with pytest.raises(NotLocal):
        LocalLlm(base_url=url)


def test_tool_calls_are_put_together_from_the_stream() -> None:
    seen: list[dict] = []
    chunks = [
        delta(role="assistant", content="", tool_calls=[
            {"index": 0, "id": "call_1", "type": "function", "function": {"name": "find_bank", "arguments": "{\"name\":"}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": "\"Johnson Bank\"}"}}]),  # the rest of call 0
        delta(tool_calls=[{"index": 1, "id": "call_2", "type": "function", "function": {"name": "get_metric", "arguments": "{not json"}}]),
        USAGE,
    ]
    llm = LocalLlm(base_url="http://127.0.0.1:11434/v1", model="m", http=client_answering(chunks, seen))
    reply = asyncio.run(llm.chat([{"role": "user", "content": "hi"}], [{"type": "function"}], timeout_s=5))
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [
        ("call_1", "find_bank", {"name": "Johnson Bank"}),
        ("call_2", "get_metric", None),
    ]
    assert (reply.prompt_tokens, reply.completion_tokens) == (120, 9)
    assert reply.first_token_s is not None and reply.first_token_s <= reply.total_s
    assert seen[0]["model"] == "m" and seen[0]["temperature"] == 0 and seen[0]["reasoning_effort"] == "none"
    assert seen[0]["stream"] is True


def test_text_is_joined_and_reasoning_effort_can_be_left_out() -> None:
    seen: list[dict] = []
    http = client_answering([delta(role="assistant", content="rea"), delta(content="dy"), USAGE], seen)
    llm = LocalLlm(base_url="http://localhost:8000/v1", model="m", reasoning_effort="", http=http)
    reply = asyncio.run(llm.chat([{"role": "user", "content": "hi"}], [], timeout_s=5))
    assert reply.content == "ready" and reply.tool_calls == [] and reply.message == {"role": "assistant", "content": "ready"}
    assert "reasoning_effort" not in seen[0] and "tools" not in seen[0]
