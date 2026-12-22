"""Prometheus metrics, on their own registry so tests and reloads start clean."""
from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

BREAKER_VALUE = {"closed": 0, "half_open": 0.5, "open": 1}


class Metrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        r = self.registry
        self.requests = Counter("routewise_requests", "Requests served", ["route", "tier", "status"], registry=r)
        self.errors = Counter("routewise_errors", "Requests refused or failed", ["code"], registry=r)
        self.escalations = Counter("routewise_escalations", "Requests sent to the strong tier",
                                   ["route", "reason"], registry=r)
        self.fallbacks = Counter("routewise_fallbacks", "Requests served after a provider failed",
                                 ["route"], registry=r)
        self.cache_hits = Counter("routewise_cache_hits", "Exact cache hits", ["route"], registry=r)
        self.cost = Counter("routewise_cost_usd", "Spend in USD", ["model"], registry=r)
        self.baseline = Counter("routewise_baseline_cost_usd", "Spend if every call had gone to the strong tier",
                                registry=r)
        self.tokens = Counter("routewise_tokens", "Tokens", ["model", "kind"], registry=r)
        self.latency = Histogram("routewise_latency_seconds", "End-to-end latency", ["route"], registry=r,
                                 buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32))
        self.breaker = Gauge("routewise_breaker_state", "0 closed, 0.5 half open, 1 open", ["provider"], registry=r)

    def observe(self, extra: dict, input_tokens: int, output_tokens: int) -> None:
        route = extra["route"]
        if extra.get("cache_hit"):
            self.cache_hits.labels(route).inc()
            self.requests.labels(route, extra.get("tier", "cache"), "cache_hit").inc()
            return
        self.requests.labels(route, extra["tier"], extra["status"]).inc()
        if extra.get("escalation"):
            self.escalations.labels(route, extra["escalation"]).inc()
        if extra.get("fallback"):
            self.fallbacks.labels(route).inc()
        self.cost.labels(extra["model"]).inc(extra["cost_usd"])
        self.baseline.inc(extra["baseline_usd"])
        self.tokens.labels(extra["model"], "input").inc(input_tokens)
        self.tokens.labels(extra["model"], "output").inc(output_tokens)
        self.latency.labels(route).observe(extra["latency_ms"] / 1000)

    def render(self, breaker_states: dict[str, str]) -> bytes:
        for name, state in breaker_states.items():
            self.breaker.labels(name).set(BREAKER_VALUE[state])
        return generate_latest(self.registry)
