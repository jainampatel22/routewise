"""The provider adapter interface. Every provider turns a ChatRequest into a Completion."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncIterator


@dataclass
class ChatRequest:
    messages: list[dict]
    max_tokens: int | None = None
    temperature: float | None = None
    response_format: dict | None = None
    reasoning_effort: str | None = None  # set by the gateway from the model config, not by clients

    def cache_fields(self) -> dict:
        return {
            "messages": self.messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "response_format": self.response_format,
            "reasoning_effort": self.reasoning_effort,
        }


@dataclass
class Completion:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    finish_reason: str = "stop"
    meta: dict = field(default_factory=dict)


@dataclass
class StreamChunk:
    """A piece of streamed text. The last chunk carries usage and done=True."""
    text: str = ""
    done: bool = False
    input_tokens: int = 0
    output_tokens: int = 0


class ProviderError(Exception):
    """A failed provider call. retryable says whether the same call may work later."""

    def __init__(self, message: str, status: int | None = None, retryable: bool = False,
                 retry_after: float | None = None, timeout: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after
        self.timeout = timeout

    @property
    def kind(self) -> str:
        if self.timeout:
            return "timeout"
        if self.status == 429:
            return "rate_limited"
        if self.status is None:
            return "unreachable"
        if self.status >= 500:
            return "server_error"
        return "bad_request"


def error_from_status(status: int, body: str, retry_after: float | None = None) -> ProviderError:
    retryable = status == 429 or status >= 500
    return ProviderError(f"HTTP {status}: {body[:200]}", status=status, retryable=retryable,
                         retry_after=retry_after)


class Provider:
    name: str = "base"

    async def complete(self, req: ChatRequest, model: str) -> Completion:
        raise NotImplementedError

    async def stream(self, req: ChatRequest, model: str) -> AsyncIterator[StreamChunk]:
        """Default: one chunk with the whole answer. Real adapters override this."""
        done = await self.complete(req, model)
        yield StreamChunk(text=done.text)
        yield StreamChunk(done=True, input_tokens=done.input_tokens, output_tokens=done.output_tokens)
