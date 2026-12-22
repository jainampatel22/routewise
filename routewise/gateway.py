"""The request path: auth, budget, idempotency, cache, route, call with fallback, check, escalate."""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

from .checks import check_output
from .metrics import Metrics
from .config import ROOT, Config, KeyConfig
from .providers import ChatRequest, ProviderError, build_providers
from .reliability import AllProvidersFailed, Caller, ChainResult
from .router import Decision, decide, user_text
from .stats import mask
from .store import Store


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


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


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
    def __init__(self, cfg: Config, db_path: str | Path | None = None, sleep=None, clock=None):
        self.cfg = cfg
        self.providers = build_providers(cfg)
        kwargs = {k: v for k, v in (("sleep", sleep), ("clock", clock)) if v}
        self.caller = Caller(cfg, self.providers, **kwargs)
        self.store = Store(db_path or os.environ.get("ROUTEWISE_DB") or ROOT / "data" / "routewise.db", cfg.timezone)
        self.keys = {k.sha256: k for k in cfg.keys}
        self.metrics = Metrics()
        self.baseline_model = cfg.models[cfg.baseline.model]

    def health(self) -> dict:
        return {"status": "ok", "mode": self.cfg.resolved_mode(), "customer": self.cfg.customer,
                "breakers": self.caller.breaker_states()}

    def auth(self, api_key: str) -> KeyConfig:
        key = self.keys.get(hashlib.sha256(api_key.encode()).hexdigest())
        if not key:
            raise GatewayError(401, "invalid_api_key", "unknown routewise key")
        return key

    def _budget(self, key: KeyConfig) -> bool:
        """Raises at the hard cap. Returns True past the soft limit (no more escalations)."""
        spent = self.store.spent_today(key.id)
        if spent >= key.daily_budget_usd:
            raise GatewayError(429, "budget_exceeded",
                               f"key {key.id} spent ${spent:.4f} of its ${key.daily_budget_usd} daily budget",
                               {"x-routewise-budget-remaining": "0"})
        return spent >= key.soft_limit * key.daily_budget_usd

    def _cost(self, model_id: str, input_tokens: int, output_tokens: int) -> float:
        return self.cfg.models[model_id].cost(input_tokens, output_tokens)

    def _baseline(self, route: str, attempts: list) -> float:
        """Estimated cost had this request gone straight to the strong tier (see BaselineConfig)."""
        for tier, r, _ in attempts:
            if tier == "strong":
                return self._cost(r.model_id, r.done.input_tokens, r.done.output_tokens)
        r = attempts[0][1]
        mult = self.cfg.baseline.output_multiplier.get(route, 1.0)
        return self.baseline_model.cost(r.done.input_tokens, round(r.done.output_tokens * mult))

    async def _tier_call(self, tier: str, req: ChatRequest) -> ChainResult:
        try:
            return await self.caller.call_chain(tier, req)
        except AllProvidersFailed as exc:
            raise GatewayError(503, "all_providers_failed", str(exc))

    def _trace(self, key_id: str | None, route: str, req: ChatRequest | None, body: dict | None = None,
               error: GatewayError | None = None) -> None:
        """One row per request in SQLite (previews masked), plus the Prometheus counters."""
        preview = mask(user_text(req.messages)) if req else ""
        if error is not None:
            self.metrics.errors.labels(error.code).inc()
            self.store.execute(
                "INSERT INTO traces (id, ts, key_id, route, status, error_code, preview, failures, attempts, "
                "cache_hit, fallback, cost_usd, baseline_usd) VALUES (?, ?, ?, ?, 'error', ?, ?, ?, '[]', 0, 0, 0, 0)",
                ("tr-" + uuid.uuid4().hex[:16], time.time(), key_id, route, error.code, preview,
                 json.dumps([str(error)])))
            return
        rw, usage = body["routewise"], body["usage"]
        self.metrics.observe(rw, usage["prompt_tokens"], usage["completion_tokens"])
        cached = bool(rw.get("cache_hit"))
        self.store.execute(
            "INSERT INTO traces VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("tr-" + uuid.uuid4().hex[:16], time.time(), key_id, route, rw.get("tier"), rw.get("model"),
             rw["decision"]["reason"], rw["decision"]["score"], None if cached else rw.get("escalation"),
             rw.get("status"), json.dumps(rw.get("failures", [])),
             0 if cached else usage["prompt_tokens"], 0 if cached else usage["completion_tokens"],
             rw.get("cost_usd", 0.0), 0.0 if cached else rw.get("baseline_usd", 0.0), rw.get("latency_ms"),
             int(cached), int(bool(rw.get("fallback")) and not cached), json.dumps(rw.get("attempts", [])),
             None, preview, mask(body["choices"][0]["message"]["content"], 400)))

    async def handle(self, body: dict, api_key: str, route_header: str | None = None,
                     tier_header: str | None = None, idempotency_key: str | None = None) -> Result:
        try:
            return await self._handle(body, api_key, route_header, tier_header, idempotency_key)
        except GatewayError as err:
            key = self.keys.get(hashlib.sha256(api_key.encode()).hexdigest())
            route = str(body.get("model") or "").removeprefix("routewise/") or route_header or "default"
            try:
                req = parse_request(body)
            except GatewayError:
                req = None
            self._trace(key.id if key else None, route, req, error=err)
            raise

    async def _handle(self, body: dict, api_key: str, route_header: str | None,
                      tier_header: str | None, idempotency_key: str | None) -> Result:
        key = self.auth(api_key)
        req = parse_request(body)
        route_name = resolve_route(self.cfg, body, route_header)
        if not idempotency_key:
            return await self._run(key, req, route_name, tier_header)

        body_hash = digest({"body": body, "route": route_name, "tier": tier_header})
        status, saved = self.store.idem_claim(key.id, idempotency_key, body_hash, self.cfg.idempotency_ttl_s)
        if status == "replay":
            return Result(saved["body"], {**saved["headers"], "x-routewise-idempotent-replay": "true"})
        if status == "mismatch":
            raise GatewayError(409, "idempotency_key_reused", "this Idempotency-Key was used with a different body")
        if status == "in_progress":
            raise GatewayError(409, "idempotency_in_progress", "a request with this Idempotency-Key is running")
        try:
            result = await self._run(key, req, route_name, tier_header)
        except Exception:
            self.store.idem_release(key.id, idempotency_key)
            raise
        self.store.idem_finish(key.id, idempotency_key, {"body": result.body, "headers": result.headers})
        return result

    async def _run(self, key: KeyConfig, req: ChatRequest, route_name: str, tier_header: str | None) -> Result:
        started = time.perf_counter()
        route = self.cfg.routes[route_name]
        soft_limited = self._budget(key)

        cacheable = route.cache and not (req.temperature or 0) > 0
        cache_key = digest({"route": route_name, "tier": tier_header, **req.cache_fields()})
        if cacheable:
            hit = self.store.cache_get(cache_key, self.cfg.cache_ttl_s)
            if hit:
                hit["routewise"] = {**hit.get("routewise", {}), "cache_hit": True, "cost_usd": 0.0,
                                    "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
                self._trace(key.id, route_name, req, hit)
                return Result(hit, {"x-routewise-cache": "hit", "x-routewise-route": route_name})

        pinned = tier_header in ("cheap", "strong")
        if pinned:
            decision = Decision(tier_header, 0.0, 1.0, "pinned")
        else:
            decision = decide(route, req.messages)
            if soft_limited and decision.tier == "strong":
                decision = Decision("cheap", decision.score, decision.confidence, "budget_soft_limit",
                                    decision.signals)
        escalation = decision.reason if decision.tier == "strong" and not pinned else None

        attempts = []
        result = await self._tier_call(decision.tier, req)
        check = check_output(self.cfg, route, user_text(req.messages), result.done.text)
        attempts.append((decision.tier, result, check))
        can_escalate = not pinned and not soft_limited and decision.tier == "cheap"
        if not check.ok and can_escalate and check.kind in route.escalate_on:
            escalation = check.kind
            result = await self._tier_call("strong", req)
            check = check_output(self.cfg, route, user_text(req.messages), result.done.text)
            attempts.append(("strong", result, check))

        cost = sum(self._cost(r.model_id, r.done.input_tokens, r.done.output_tokens) for _, r, _ in attempts)
        baseline = self._baseline(route_name, attempts)
        self.store.add_spend(key.id, cost)
        in_tok = sum(r.done.input_tokens for _, r, _ in attempts)
        out_tok = sum(r.done.output_tokens for _, r, _ in attempts)
        extra = {
            "route": route_name,
            "tier": attempts[-1][0],
            "model": result.model_id,
            "status": "ok" if check.ok else "needs_review",
            "failures": check.failures,
            "decision": {"reason": decision.reason, "score": decision.score,
                         "confidence": decision.confidence, "signals": decision.signals},
            "escalation": escalation,
            "attempts": [{"tier": t, "model": r.model_id, "ok": c.ok, "failures": c.failures, "path": r.path}
                         for t, r, c in attempts],
            "fallback": any(r.fell_back for _, r, _ in attempts),
            "cache_hit": False,
            "cost_usd": round(cost, 8),
            "baseline_usd": round(baseline, 8),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        body = openai_body(check.text, result.done.model, in_tok, out_tok, result.done.finish_reason, extra)
        headers = {"x-routewise-route": route_name, "x-routewise-model": result.model_id,
                   "x-routewise-status": extra["status"], "x-routewise-cache": "miss"}
        if check.ok and cacheable:
            self.store.cache_put(cache_key, body)
        self._trace(key.id, route_name, req, body)
        return Result(body, headers)

    async def stream(self, body: dict, api_key: str, route_header: str | None = None,
                     tier_header: str | None = None, idempotency_key: str | None = None) -> StreamResult:
        route_name = resolve_route(self.cfg, body, route_header)
        route = self.cfg.routes[route_name]
        if route.guardrails or route.json_schema:
            # Checks need the whole answer, so checked routes buffer, check, then stream the result.
            result = await self.handle(body, api_key, route_header, tier_header, idempotency_key)
            return StreamResult(self._replay_as_sse(result.body), result.headers)
        key = self.auth(api_key)
        req = parse_request(body)
        self._budget(key)
        tier = tier_header if tier_header in ("cheap", "strong") else "cheap"
        return StreamResult(self._passthrough(key, req, tier, route_name), {"x-routewise-route": route_name})

    async def _passthrough(self, key: KeyConfig, req: ChatRequest, tier: str,
                           route_name: str) -> AsyncIterator[str]:
        """Stream straight from the provider. Falls back to the next model only before the first token."""
        cid = "chatcmpl-" + uuid.uuid4().hex[:24]
        started = time.perf_counter()
        path = []
        for model_id in self.cfg.chain(tier):
            m = self.cfg.models[model_id]
            breaker = self.caller.breakers[m.provider]
            if not self.cfg.has_key(model_id) or not breaker.allow():
                path.append({"model": model_id, "outcome": "skipped"})
                continue
            chunks = self.providers[m.provider].stream(req, m.model)
            try:
                first = await anext(chunks)
            except ProviderError as err:
                if err.retryable:
                    breaker.failure()
                path.append({"model": model_id, "outcome": f"failed: {err.kind}"})
                continue
            path.append({"model": model_id, "outcome": "ok"})
            breaker.success()
            yield sse_chunk(cid, m.model, {"role": "assistant"})
            usage = None
            async for chunk in _prepend(first, chunks):
                if chunk.done:
                    usage = {"prompt_tokens": chunk.input_tokens, "completion_tokens": chunk.output_tokens,
                             "total_tokens": chunk.input_tokens + chunk.output_tokens}
                    self.store.add_spend(key.id, m.cost(chunk.input_tokens, chunk.output_tokens))
                elif chunk.text:
                    yield sse_chunk(cid, m.model, {"content": chunk.text})
            yield sse_chunk(cid, m.model, {}, finish="stop", usage=usage)
            yield "data: [DONE]\n\n"
            usage = usage or {"prompt_tokens": 0, "completion_tokens": 0}
            cost = baseline = self._cost(model_id, usage["prompt_tokens"], usage["completion_tokens"])
            extra = {"route": route_name, "tier": tier, "model": model_id, "status": "ok", "failures": [],
                     "decision": {"reason": "passthrough", "score": 0.0}, "escalation": None,
                     "attempts": [{"tier": tier, "model": model_id, "ok": True, "failures": [], "path": path}],
                     "fallback": len(path) > 1, "cache_hit": False, "cost_usd": cost, "baseline_usd": baseline,
                     "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
            self._trace(key.id, route_name, req, {"routewise": extra, "usage": usage,
                                                  "choices": [{"message": {"content": "(streamed)"}}]})
            return
        err = {"error": {"code": "all_providers_failed", "message": f"every {tier} model failed"}}
        yield f"data: {json.dumps(err)}\n\n"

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


async def _prepend(first, rest):
    yield first
    async for item in rest:
        yield item
