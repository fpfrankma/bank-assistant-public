"""The model client: local only, and the OpenAI chat format in and out."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from bankassist.llm import LocalLlm, ModelError, NotLocal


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


def test_the_chat_client_ignores_proxy_settings_in_the_environment(monkeypatch) -> None:
    """A proxy set in the environment must not carry a request for the local model elsewhere."""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:8899")
    llm = LocalLlm(base_url="http://127.0.0.1:11434/v1")
    try:
        assert llm.http.trust_env is False
    finally:
        asyncio.run(llm.http.aclose())


def test_the_embedding_and_digest_requests_ignore_proxy_settings(monkeypatch) -> None:
    from unittest.mock import MagicMock
    from bankassist.embed import Embedder
    from bankassist.versions import model_digest
    post, get = MagicMock(), MagicMock()
    post.return_value.json.return_value = {"data": [{"embedding": [0.0], "index": 0}]}
    get.return_value.json.return_value = {"models": []}
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    Embedder(base_url="http://127.0.0.1:11434/v1").embed(["test"])
    model_digest("http://127.0.0.1:11434/v1", "test")
    assert post.call_args.kwargs["trust_env"] is False and get.call_args.kwargs["trust_env"] is False


def test_the_digest_is_never_asked_of_another_machine(monkeypatch) -> None:
    from unittest.mock import MagicMock
    from bankassist.versions import model_digest
    get = MagicMock()
    monkeypatch.setattr(httpx, "get", get)
    with pytest.raises(NotLocal):
        model_digest("https://example.invalid/v1", "test")
    get.assert_not_called()


def test_a_reply_stopped_at_the_token_limit_says_so() -> None:
    def chat(reason: str):
        end = {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]}
        return asyncio.run(LocalLlm(http=client_answering([delta(content="{F1} {F"), end, USAGE], [])).chat([], [], 5))
    assert chat("length").cut and not chat("stop").cut


def test_an_error_inside_the_stream_is_not_taken_for_a_reply() -> None:
    with pytest.raises(ModelError, match="out of memory"):
        asyncio.run(LocalLlm(http=client_answering([delta(content="{F1}"), {"error": {"message": "out of memory"}}], [])).chat([], [], 5))
