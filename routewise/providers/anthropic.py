"""Anthropic Messages API adapter. Converts OpenAI-style messages (system goes to a top-level field)."""
from __future__ import annotations

import json
import os
from typing import AsyncIterator

import httpx

from .base import ChatRequest, Completion, Provider, ProviderError, StreamChunk, error_from_status


class AnthropicProvider(Provider):
    def __init__(self, name: str = "anthropic", base_url: str = "https://api.anthropic.com",
                 api_key_env: str = "ANTHROPIC_API_KEY", timeout_s: float = 30.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.transport = transport

    @property
    def has_key(self) -> bool:
        return bool(os.environ.get(self.api_key_env))

    def _headers(self) -> dict:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise ProviderError(f"{self.api_key_env} is not set", retryable=False)
        return {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}

    @staticmethod
    def _body(req: ChatRequest, model: str, stream: bool) -> dict:
        system = "\n\n".join(m["content"] for m in req.messages if m["role"] == "system")
        turns = [{"role": m["role"], "content": m["content"]} for m in req.messages if m["role"] != "system"]
        body = {"model": model, "messages": turns, "max_tokens": req.max_tokens or 1024}
        if system:
            body["system"] = system
        if req.temperature is not None:
            body["temperature"] = req.temperature
        if stream:
            body["stream"] = True
        return body

    async def _post(self, client: httpx.AsyncClient, body: dict) -> httpx.Response:
        try:
            return await client.post(f"{self.base_url}/v1/messages", headers=self._headers(), json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {self.timeout_s}s", retryable=True, timeout=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"connection failed: {type(exc).__name__}", retryable=True) from exc

    async def complete(self, req: ChatRequest, model: str) -> Completion:
        async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as client:
            resp = await self._post(client, self._body(req, model, stream=False))
        if resp.status_code != 200:
            # Anthropic uses 529 for overloaded; error_from_status treats any 5xx as retryable.
            raise error_from_status(resp.status_code, resp.text)
        data = resp.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        if not text.strip():
            raise ProviderError("empty answer", retryable=False)
        usage = data.get("usage") or {}
        return Completion(text=text, model=model, input_tokens=int(usage.get("input_tokens") or 0),
                          output_tokens=int(usage.get("output_tokens") or 0),
                          finish_reason="length" if data.get("stop_reason") == "max_tokens" else "stop")

    async def stream(self, req: ChatRequest, model: str) -> AsyncIterator[StreamChunk]:
        prompt = output = 0
        async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as client:
            resp = await self._post(client, self._body(req, model, stream=True))
            if resp.status_code != 200:
                raise error_from_status(resp.status_code, resp.text)
            for line in resp.text.splitlines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:].strip())
                kind = event.get("type")
                if kind == "message_start":
                    prompt = int(event["message"].get("usage", {}).get("input_tokens") or 0)
                elif kind == "content_block_delta" and event["delta"].get("type") == "text_delta":
                    yield StreamChunk(text=event["delta"]["text"])
                elif kind == "message_delta":
                    output = int((event.get("usage") or {}).get("output_tokens") or 0)
        yield StreamChunk(done=True, input_tokens=prompt, output_tokens=output)
