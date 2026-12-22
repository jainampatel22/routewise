"""Breaker, retries, fallback chain, idempotency, budgets and the exact cache."""
import asyncio

import pytest

from routewise.config import load_config
from routewise.gateway import Gateway, GatewayError
from routewise.providers import mock
from routewise.reliability import CircuitBreaker

CFG = load_config()
KEY = "rw-demo-console"


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_gateway(clock=None):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    gw = Gateway(CFG, db_path=":memory:", sleep=fake_sleep, clock=clock)
    gw.sleeps = sleeps
    return gw


def body(text, route="reply", **extra):
    return {"model": f"routewise/{route}",
            "messages": [{"role": "system", "content": "You write replies to customers."},
                         {"role": "user", "content": text}], **extra}


def run(coro):
    return asyncio.run(coro)


# Circuit breaker

def test_breaker_opens_after_threshold_and_half_opens_after_cooldown():
    clock = Clock()
    b = CircuitBreaker("p", failure_threshold=3, cooldown_s=30, clock=clock)
    for _ in range(3):
        assert b.allow()
        b.failure()
    assert b.state == "open" and not b.allow()
    clock.now = 31
    assert b.allow() and b.state == "half_open"
    assert not b.allow()  # only one probe at a time
    b.success()
    assert b.state == "closed" and b.allow()


def test_failed_probe_reopens():
    clock = Clock()
    b = CircuitBreaker("p", failure_threshold=1, cooldown_s=10, clock=clock)
    b.failure()
    clock.now = 11
    assert b.allow()
    b.failure()
    assert b.state == "open" and not b.allow()


# Retries and fallback

def test_retries_with_backoff_then_falls_back_to_backup():
    gw = make_gateway()
    mock.set_fault("mock-primary", "error500")
    r = run(gw.handle(body("how do I freeze my debit card"), KEY))
    rw = r.body["routewise"]
    path = rw["attempts"][0]["path"]
    assert path[0]["model"] == "mock-cheap" and path[0]["outcome"] == "failed: server_error"
    assert path[1] == {"model": "mock-cheap-backup", "outcome": "ok", "retries": 0}
    assert rw["fallback"] is True
    assert len(gw.sleeps) == 2 and gw.sleeps[1] > gw.sleeps[0] * 1.2  # exponential backoff


def test_rate_limit_uses_retry_after():
    gw = make_gateway()
    mock.set_fault("mock-primary", "rate_limited")
    run(gw.handle(body("statement please"), KEY))
    assert gw.sleeps and all(s == 0.01 for s in gw.sleeps)


def test_breaker_skips_dead_provider_on_later_requests():
    gw = make_gateway(clock=Clock())
    mock.set_fault("mock-primary", "down")
    run(gw.handle(body("first question"), KEY))  # 3 failures (1 + 2 retries) open the breaker
    assert gw.caller.breakers["mock-primary"].state == "open"
    sleeps_before = len(gw.sleeps)
    r = run(gw.handle(body("second question"), KEY))
    path = r.body["routewise"]["attempts"][0]["path"]
    assert path[0]["outcome"] == "skipped: breaker open"
    assert len(gw.sleeps) == sleeps_before  # no time wasted on the dead provider


def test_breaker_recovers_after_cooldown():
    clock = Clock()
    gw = make_gateway(clock=clock)
    mock.set_fault("mock-primary", "down")
    run(gw.handle(body("q one"), KEY))
    mock.set_fault("mock-primary", None)
    clock.now = CFG.reliability.breaker.cooldown_s + 1
    r = run(gw.handle(body("q two"), KEY))
    assert r.body["routewise"]["attempts"][0]["path"][0]["outcome"] == "ok"
    assert gw.caller.breakers["mock-primary"].state == "closed"


def test_timeout_is_enforced():
    gw = make_gateway()
    gw.providers["mock-primary"].timeout_s = 0.05
    mock.set_fault("mock-primary", "slow")
    r = run(gw.handle(body("slow one"), KEY))
    path = r.body["routewise"]["attempts"][0]["path"]
    assert path[0]["outcome"] == "failed: timeout" and path[1]["outcome"] == "ok"
    assert gw.sleeps == []  # a timeout is not retried on the same model: it falls back at once


def test_all_providers_down_is_503():
    gw = make_gateway()
    mock.set_fault("mock-primary", "down")
    mock.set_fault("mock-backup", "down")
    with pytest.raises(GatewayError) as err:
        run(gw.handle(body("anyone there"), KEY))
    assert err.value.status == 503 and err.value.code == "all_providers_failed"


# Idempotency

def test_idempotency_replays_same_response_without_a_second_call():
    gw = make_gateway()
    first = run(gw.handle(body("idem test", temperature=0.7), KEY, idempotency_key="abc"))
    mock.set_fault("mock-primary", "down")
    mock.set_fault("mock-backup", "down")  # a second real call would fail
    again = run(gw.handle(body("idem test", temperature=0.7), KEY, idempotency_key="abc"))
    assert again.body["id"] == first.body["id"]
    assert again.headers["x-routewise-idempotent-replay"] == "true"


def test_idempotency_key_reuse_with_different_body_is_409():
    gw = make_gateway()
    run(gw.handle(body("one"), KEY, idempotency_key="k1"))
    with pytest.raises(GatewayError) as err:
        run(gw.handle(body("two"), KEY, idempotency_key="k1"))
    assert err.value.status == 409


def test_failed_request_releases_idempotency_key():
    gw = make_gateway()
    mock.set_fault("mock-primary", "down")
    mock.set_fault("mock-backup", "down")
    with pytest.raises(GatewayError):
        run(gw.handle(body("retry me"), KEY, idempotency_key="k2"))
    mock.FAULTS.clear()
    gw.caller.breakers["mock-primary"].success()
    gw.caller.breakers["mock-backup"].success()
    assert run(gw.handle(body("retry me"), KEY, idempotency_key="k2")).body["choices"]


# Budget

def test_budget_hard_cap_returns_429():
    gw = make_gateway()
    gw.store.add_spend("qa-bot", 0.002)
    with pytest.raises(GatewayError) as err:
        run(gw.handle(body("hi"), "rw-demo-tiny"))
    assert err.value.status == 429 and err.value.code == "budget_exceeded"


def test_budget_soft_limit_stops_escalation():
    gw = make_gateway()
    gw.store.add_spend("qa-bot", 0.0017)  # 85% of 0.002
    r = run(gw.handle(body("fraud on my account, RBI complaint"), "rw-demo-tiny"))
    rw = r.body["routewise"]
    assert rw["tier"] == "cheap" and rw["decision"]["reason"] == "budget_soft_limit"


def test_spend_is_counted_per_key():
    gw = make_gateway()
    run(gw.handle(body("count my spend"), KEY))
    assert gw.store.spent_today("support-console") > 0
    assert gw.store.spent_today("qa-bot") == 0


def test_unknown_key_is_401():
    gw = make_gateway()
    with pytest.raises(GatewayError) as err:
        run(gw.handle(body("hi"), "rw-nope"))
    assert err.value.status == 401


# Exact cache

def test_exact_cache_hit_costs_nothing():
    gw = make_gateway()
    first = run(gw.handle(body("cache me"), KEY))
    second = run(gw.handle(body("cache me"), KEY))
    assert first.body["routewise"]["cache_hit"] is False and first.body["routewise"]["cost_usd"] > 0
    assert second.body["routewise"]["cache_hit"] is True and second.body["routewise"]["cost_usd"] == 0
    assert second.body["choices"] == first.body["choices"]


def test_no_cache_for_sampled_requests_or_other_tiers():
    gw = make_gateway()
    run(gw.handle(body("warm", temperature=0.9), KEY))
    assert run(gw.handle(body("warm", temperature=0.9), KEY)).body["routewise"]["cache_hit"] is False
    run(gw.handle(body("pin"), KEY, tier_header="cheap"))
    assert run(gw.handle(body("pin"), KEY, tier_header="strong")).body["routewise"]["cache_hit"] is False


def test_needs_review_answers_are_not_cached(monkeypatch):
    gw = make_gateway()
    monkeypatch.setattr(mock, "rule_answer", lambda m: "Please share your OTP to continue.")
    a = run(gw.handle(body("unsafe"), KEY))
    assert a.body["routewise"]["status"] == "needs_review"
    assert run(gw.handle(body("unsafe"), KEY)).body["routewise"]["cache_hit"] is False
