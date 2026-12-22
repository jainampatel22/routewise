"""The request path: parse, pick a model, call it, shape an OpenAI response."""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import AsyncIterator

from .config import Config
from .providers import ChatRequest, Completion, ProviderError, build_providers


class GatewayError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.headers = headers or {}


@dataclass
class Result:
    body: dict
    headers: dict = field(default_factory=dict)


@dataclass
class StreamResult:
    events: AsyncIterator[str]
    headers: dict = field(default_factory=dict)


def parse_request(body: dict) -> ChatRequest:
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise GatewayError(400, "invalid_request", "messages must be a non-empty list")
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant") \
                or not isinstance(m.get("content"), str):
            raise GatewayError(400, "invalid_request", "each message needs a role and string content")
    return ChatRequest(messages=[{"role": m["role"], "content": m["content"]} for m in messages],
                       max_tokens=body.get("max_tokens"), temperature=body.get("temperature"),
                       response_format=body.get("response_format"))


def resolve_route(cfg: Config, body: dict, route_header: str | None) -> str:
    """The route comes from the header, or from model "routewise/<route>", else "default"."""
    name = route_header
    model = str(body.get("model") or "")
    if not name and model.startswith("routewise/"):
        name = model.split("/", 1)[1]
    name = name or "default"
    if name not in cfg.routes:
        raise GatewayError(400, "unknown_route", f"unknown route '{name}'. Known: {', '.join(cfg.routes)}")
    return name


def openai_body(text: str, model: str, input_tokens: int, output_tokens: int, finish: str = "stop",
                extra: dict | None = None) -> dict:
    body = {
        "id": "chatcmpl-" + uuid.uuid4().hex[:24],
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
        "usage": {"prompt_tokens": input_tokens, "completion_tokens": output_tokens,
                  "total_tokens": input_tokens + output_tokens},
    }
    if extra:
        body["routewise"] = extra
    return body


def sse_chunk(cid: str, model: str, delta: dict, finish: str | None = None, usage: dict | None = None) -> str:
    event = {"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
             "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage:
        event["usage"] = usage
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


class Gateway:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.providers = build_providers(cfg)

    def health(self) -> dict:
        return {"status": "ok", "mode": self.cfg.resolved_mode(), "customer": self.cfg.customer}

    def _first_model(self, tier: str) -> str:
        chain = [m for m in self.cfg.chain(tier) if self.cfg.has_key(m)]
        if not chain:
            raise GatewayError(503, "no_provider", f"no {tier} model has a key")
        return chain[0]

    async def _call(self, model_id: str, req: ChatRequest) -> Completion:
        m = self.cfg.models[model_id]
        if m.max_tokens_floor and (req.max_tokens or 0) < m.max_tokens_floor:
            req = ChatRequest(req.messages, m.max_tokens_floor, req.temperature, req.response_format)
        return await self.providers[m.provider].complete(req, m.model)

    async def handle(self, body: dict, api_key: str, route_header: str | None = None,
                     tier_header: str | None = None, idempotency_key: str | None = None) -> Result:
        req = parse_request(body)
        route = resolve_route(self.cfg, body, route_header)
        tier = tier_header if tier_header in ("cheap", "strong") else "cheap"
        model_id = self._first_model(tier)
        try:
            done = await self._call(model_id, req)
        except ProviderError as exc:
            raise GatewayError(502, "provider_error", str(exc))
        return Result(openai_body(done.text, done.model, done.input_tokens, done.output_tokens,
                                  extra={"route": route, "tier": tier, "model": model_id}))

    async def stream(self, body: dict, api_key: str, **kwargs) -> StreamResult:
        result = await self.handle(body, api_key, **kwargs)
        return StreamResult(self._replay_as_sse(result.body), result.headers)

    @staticmethod
    async def _replay_as_sse(body: dict) -> AsyncIterator[str]:
        cid, model = body["id"], body["model"]
        text = body["choices"][0]["message"]["content"]
        yield sse_chunk(cid, model, {"role": "assistant"})
        words = text.split(" ")
        for i in range(0, len(words), 8):
            piece = " ".join(words[i:i + 8]) + (" " if i + 8 < len(words) else "")
            yield sse_chunk(cid, model, {"content": piece})
        yield sse_chunk(cid, model, {}, finish=body["choices"][0]["finish_reason"], usage=body["usage"])
        yield "data: [DONE]\n\n"
