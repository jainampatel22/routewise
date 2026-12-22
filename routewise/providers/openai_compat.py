"""OpenAI chat completions over HTTP. Also the base for Gemini's OpenAI-compatible endpoint."""
from __future__ import annotations

import json
import os
from typing import AsyncIterator

import httpx

from .base import ChatRequest, Completion, Provider, ProviderError, StreamChunk, error_from_status


def _retry_after(resp: httpx.Response) -> float | None:
    value = resp.headers.get("retry-after")
    try:
        return float(value) if value else None
    except ValueError:
        return None


class OpenAIProvider(Provider):
    def __init__(self, name: str, base_url: str, api_key_env: str, timeout_s: float = 20.0,
                 extra_body: dict | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 extra_headers: dict | None = None):
        self.name = name
        self.extra_headers = extra_headers or {}
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.extra_body = extra_body or {}
        self.transport = transport

    @property
    def has_key(self) -> bool:
        return bool(os.environ.get(self.api_key_env))

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport)

    def _headers(self) -> dict:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise ProviderError(f"{self.api_key_env} is not set", status=None, retryable=False)
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **self.extra_headers}

    def _body(self, req: ChatRequest, model: str, stream: bool) -> dict:
        body = {"model": model, "messages": req.messages, **self.extra_body}
        if req.max_tokens is not None:
            body["max_tokens"] = req.max_tokens
        if req.temperature is not None:
            body["temperature"] = req.temperature
        if req.response_format is not None:
            body["response_format"] = req.response_format
        if req.reasoning_effort:
            body["reasoning_effort"] = req.reasoning_effort
        if stream:
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
        return body

    def _parse(self, data: dict, model: str) -> Completion:
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        prompt = int(usage.get("prompt_tokens") or 0)
        total = int(usage.get("total_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        # Gemini bills thinking tokens as output and leaves them out of completion_tokens.
        output = max(completion, total - prompt)
        if not text.strip():
            raise ProviderError("empty answer", status=None, retryable=False)
        return Completion(text=text, model=model, input_tokens=prompt, output_tokens=output,
                          finish_reason=choice.get("finish_reason") or "stop")

    async def complete(self, req: ChatRequest, model: str) -> Completion:
        headers = self._headers()
        try:
            async with self._client() as client:
                resp = await client.post(f"{self.base_url}/chat/completions", headers=headers,
                                         json=self._body(req, model, stream=False))
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {self.timeout_s}s", retryable=True, timeout=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"connection failed: {type(exc).__name__}", retryable=True) from exc
        if resp.status_code != 200:
            raise error_from_status(resp.status_code, resp.text, _retry_after(resp))
        return self._parse(resp.json(), model)

    async def stream(self, req: ChatRequest, model: str) -> AsyncIterator[StreamChunk]:
        headers = self._headers()
        prompt = output = 0
        try:
            async with self._client() as client:
                async with client.stream("POST", f"{self.base_url}/chat/completions", headers=headers,
                                         json=self._body(req, model, stream=True)) as resp:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode(errors="replace")
                        raise error_from_status(resp.status_code, body, _retry_after(resp))
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        event = json.loads(payload)
                        if event.get("usage"):
                            usage = event["usage"]
                            prompt = int(usage.get("prompt_tokens") or 0)
                            output = max(int(usage.get("completion_tokens") or 0),
                                         int(usage.get("total_tokens") or 0) - prompt)
                        for choice in event.get("choices") or []:
                            delta = (choice.get("delta") or {}).get("content")
                            if delta:
                                yield StreamChunk(text=delta)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {self.timeout_s}s", retryable=True, timeout=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"connection failed: {type(exc).__name__}", retryable=True) from exc
        yield StreamChunk(done=True, input_tokens=prompt, output_tokens=output)


OPENROUTER_URL = "https://openrouter.ai/api/v1"


def openrouter_headers() -> dict:
    """OpenRouter asks apps to name themselves: the site URL and a title."""
    site = os.environ.get("OPENROUTER_SITE_URL") or "https://github.com/jainampatel22/routewise"
    return {"HTTP-Referer": site, "X-Title": "routewise"}


class GeminiProvider(OpenAIProvider):
    """Gemini through its OpenAI-compatible endpoint. Models think by default and thinking tokens
    are billed as output, so the gateway sends reasoning_effort from the model config, and an
    empty answer (all tokens spent thinking) counts as a failure."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"

    def __init__(self, name: str = "gemini", api_key_env: str = "GEMINI_API_KEY", timeout_s: float = 30.0,
                 base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        super().__init__(name, base_url or self.BASE_URL, api_key_env, timeout_s, transport=transport)
