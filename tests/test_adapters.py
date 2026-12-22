"""Adapters against stubbed HTTP: request shape, parsing, errors, streaming."""
import asyncio
import json

import httpx
import pytest

from routewise.providers.anthropic import AnthropicProvider
from routewise.providers.base import ChatRequest, ProviderError
from routewise.providers.openai_compat import GeminiProvider, OpenAIProvider

REQ = ChatRequest(messages=[{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}],
                  max_tokens=50, temperature=0)


def run(coro):
    return asyncio.run(coro)


def transport(handler):
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("TEST_OPENAI_KEY", "sk-test")
    monkeypatch.setenv("TEST_GEMINI_KEY", "g-test")
    monkeypatch.setenv("TEST_ANTHROPIC_KEY", "a-test")


def openai_ok(text="hello", prompt=10, completion=3, total=None):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion,
                      "total_tokens": total if total is not None else prompt + completion}}


def test_openai_sends_bearer_and_parses_usage():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx.Response(200, json=openai_ok())

    p = OpenAIProvider("openai", "https://api.example/v1", "TEST_OPENAI_KEY", transport=transport(handler))
    done = run(p.complete(REQ, "gpt-4o-mini"))
    assert done.text == "hello" and done.input_tokens == 10 and done.output_tokens == 3
    assert seen["auth"] == "Bearer sk-test"
    assert seen["url"] == "https://api.example/v1/chat/completions"
    assert seen["body"]["max_tokens"] == 50 and seen["body"]["model"] == "gpt-4o-mini"


def test_gemini_sets_reasoning_effort_and_counts_thinking_as_output():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=openai_ok(prompt=10, completion=3, total=40))

    p = GeminiProvider(api_key_env="TEST_GEMINI_KEY", transport=transport(handler),
                       reasoning_effort={"gemini-3.5-flash-lite": "none"})
    done = run(p.complete(REQ, "gemini-3.5-flash-lite"))
    assert seen["body"]["reasoning_effort"] == "none"
    assert done.output_tokens == 30  # 40 total - 10 prompt: thinking tokens are billed


def test_empty_answer_is_an_error():
    p = OpenAIProvider("openai", "https://x/v1", "TEST_OPENAI_KEY",
                       transport=transport(lambda r: httpx.Response(200, json=openai_ok(text=""))))
    with pytest.raises(ProviderError, match="empty"):
        run(p.complete(REQ, "m"))


@pytest.mark.parametrize("status,retryable,kind", [(429, True, "rate_limited"), (503, True, "server_error"),
                                                    (400, False, "bad_request")])
def test_http_errors_are_classified(status, retryable, kind):
    p = OpenAIProvider("openai", "https://x/v1", "TEST_OPENAI_KEY",
                       transport=transport(lambda r: httpx.Response(status, text="nope",
                                                                    headers={"retry-after": "2"})))
    with pytest.raises(ProviderError) as err:
        run(p.complete(REQ, "m"))
    assert err.value.retryable is retryable and err.value.kind == kind
    assert err.value.retry_after == 2.0


def test_timeout_is_retryable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    p = OpenAIProvider("openai", "https://x/v1", "TEST_OPENAI_KEY", transport=transport(handler))
    with pytest.raises(ProviderError) as err:
        run(p.complete(REQ, "m"))
    assert err.value.retryable and err.value.kind == "unreachable"


def test_missing_key_is_not_retryable(monkeypatch):
    monkeypatch.delenv("TEST_OPENAI_KEY")
    p = OpenAIProvider("openai", "https://x/v1", "TEST_OPENAI_KEY")
    with pytest.raises(ProviderError) as err:
        run(p.complete(REQ, "m"))
    assert not err.value.retryable


def test_openai_stream_parses_deltas_and_usage():
    events = [
        {"choices": [{"delta": {"content": "Hel"}}]},
        {"choices": [{"delta": {"content": "lo"}}]},
        {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}},
    ]
    sse = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    p = OpenAIProvider("openai", "https://x/v1", "TEST_OPENAI_KEY",
                       transport=transport(lambda r: httpx.Response(200, text=sse)))

    async def collect():
        return [c async for c in p.stream(REQ, "m")]

    chunks = run(collect())
    assert "".join(c.text for c in chunks) == "Hello"
    assert chunks[-1].done and chunks[-1].input_tokens == 7 and chunks[-1].output_tokens == 2


def test_anthropic_moves_system_and_parses_blocks():
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "hey"}], "stop_reason": "end_turn",
                                         "usage": {"input_tokens": 12, "output_tokens": 4}})

    p = AnthropicProvider(api_key_env="TEST_ANTHROPIC_KEY", transport=transport(handler))
    done = run(p.complete(REQ, "claude-haiku-4-5"))
    assert done.text == "hey" and done.input_tokens == 12 and done.output_tokens == 4
    assert seen["headers"]["x-api-key"] == "a-test" and seen["headers"]["anthropic-version"]
    assert seen["body"]["system"] == "be brief"
    assert [m["role"] for m in seen["body"]["messages"]] == ["user"]


def test_anthropic_overloaded_is_retryable():
    p = AnthropicProvider(api_key_env="TEST_ANTHROPIC_KEY",
                          transport=transport(lambda r: httpx.Response(529, text="overloaded")))
    with pytest.raises(ProviderError) as err:
        run(p.complete(REQ, "m"))
    assert err.value.retryable


def test_anthropic_stream():
    lines = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi "}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "there"}},
        {"type": "message_delta", "usage": {"output_tokens": 2}},
    ]
    sse = "".join(f"event: x\ndata: {json.dumps(e)}\n\n" for e in lines)
    p = AnthropicProvider(api_key_env="TEST_ANTHROPIC_KEY", transport=transport(lambda r: httpx.Response(200, text=sse)))

    async def collect():
        return [c async for c in p.stream(REQ, "m")]

    chunks = run(collect())
    assert "".join(c.text for c in chunks) == "Hi there"
    assert chunks[-1].input_tokens == 5 and chunks[-1].output_tokens == 2
