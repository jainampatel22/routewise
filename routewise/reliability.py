"""Timeouts, retries with backoff, a circuit breaker per provider, and the fallback chain."""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field

from .config import Config
from .providers import ChatRequest, Completion, Provider, ProviderError


class CircuitBreaker:
    """closed: calls go through. open: calls are skipped until the cooldown ends.
    half_open: one probe call is let through; success closes, failure opens again."""

    def __init__(self, name: str, failure_threshold: int = 3, cooldown_s: float = 30.0, clock=time.monotonic):
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self.clock = clock
        self.state = "closed"
        self.failures = 0
        self.opened_at = 0.0
        self.probe_in_flight = False
        self.transitions: list[tuple[float, str]] = []

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.transitions.append((time.time(), state))

    def allow(self) -> bool:
        if self.state == "open" and self.clock() - self.opened_at >= self.cooldown_s:
            self._set("half_open")
            self.probe_in_flight = False
        if self.state == "closed":
            return True
        if self.state == "half_open" and not self.probe_in_flight:
            self.probe_in_flight = True
            return True
        return False

    def success(self) -> None:
        self.failures = 0
        self.probe_in_flight = False
        self._set("closed")

    def failure(self) -> None:
        self.failures += 1
        self.probe_in_flight = False
        if self.state == "half_open" or self.failures >= self.failure_threshold:
            self.opened_at = self.clock()
            self._set("open")


@dataclass
class ChainResult:
    done: Completion
    model_id: str
    path: list[dict] = field(default_factory=list)  # every model tried, with what happened

    @property
    def fell_back(self) -> bool:
        return any(step["outcome"] != "ok" for step in self.path)


class AllProvidersFailed(Exception):
    def __init__(self, tier: str, path: list[dict]):
        super().__init__(f"every {tier} model failed: " + "; ".join(f"{p['model']} {p['outcome']}" for p in path))
        self.tier = tier
        self.path = path


class Caller:
    def __init__(self, cfg: Config, providers: dict[str, Provider], sleep=asyncio.sleep, clock=time.monotonic):
        self.cfg = cfg
        self.providers = providers
        self.sleep = sleep
        r = cfg.reliability
        self.breakers = {name: CircuitBreaker(name, r.breaker.failure_threshold, r.breaker.cooldown_s, clock)
                         for name in providers}

    def _backoff(self, attempt: int, err: ProviderError) -> float:
        r = self.cfg.reliability
        if err.retry_after is not None:
            return min(err.retry_after, r.backoff_max_s)
        return min(r.backoff_base_s * (2 ** attempt) * (0.8 + 0.4 * random.random()), r.backoff_max_s)

    async def call_model(self, model_id: str, req: ChatRequest) -> tuple[Completion, int]:
        """One model with retries. Returns the completion and how many retries it took."""
        m = self.cfg.models[model_id]
        provider = self.providers[m.provider]
        breaker = self.breakers[m.provider]
        timeout = self.cfg.providers[m.provider].timeout_s
        max_tokens = max(req.max_tokens or 0, m.max_tokens_floor or 0) or None
        req = ChatRequest(req.messages, max_tokens, req.temperature, req.response_format, m.reasoning_effort)
        retries = self.cfg.reliability.retries
        for attempt in range(retries + 1):
            try:
                done = await asyncio.wait_for(provider.complete(req, m.model), timeout=timeout + 1)
                breaker.success()
                return done, attempt
            except asyncio.TimeoutError:
                err = ProviderError(f"timeout after {timeout}s", retryable=True, timeout=True)
            except ProviderError as exc:
                err = exc
            if not err.retryable:  # our request or the answer was bad; the provider is not down
                raise err
            breaker.failure()
            # A timeout already cost the caller the full wait, so it moves to the next model in the
            # chain instead of waiting again here (found in the hang drill, docs/POSTMORTEM-drill.md).
            if err.timeout or attempt == retries or not breaker.allow():
                raise err
            await self.sleep(self._backoff(attempt, err))
        raise AssertionError("unreachable")

    async def call_chain(self, tier: str, req: ChatRequest) -> ChainResult:
        path: list[dict] = []
        for model_id in self.cfg.chain(tier):
            provider = self.cfg.models[model_id].provider
            if not self.cfg.has_key(model_id):
                path.append({"model": model_id, "outcome": "skipped: no key"})
                continue
            if not self.breakers[provider].allow():
                path.append({"model": model_id, "outcome": "skipped: breaker open"})
                continue
            try:
                done, retries = await self.call_model(model_id, req)
            except ProviderError as err:
                path.append({"model": model_id, "outcome": f"failed: {err.kind}", "error": str(err)[:160]})
                continue
            path.append({"model": model_id, "outcome": "ok", "retries": retries})
            return ChainResult(done, model_id, path)
        raise AllProvidersFailed(tier, path)

    def breaker_states(self) -> dict[str, str]:
        return {name: b.state for name, b in self.breakers.items()}
