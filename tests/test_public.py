"""OpenRouter as a provider (stubbed HTTP, no real calls) and the public-demo cost guard."""
import asyncio

import httpx
from fastapi.testclient import TestClient

from routewise import app as app_module
from routewise.config import load_config
from routewise.providers import build_providers
from routewise.providers.base import ChatRequest
from routewise.public import PublicGuard

AUTH = {"Authorization": "Bearer rw-demo-console"}
REQ = ChatRequest(messages=[{"role": "user", "content": "hi"}], max_tokens=50, temperature=0)


def test_openrouter_request_shape_headers_and_model_override(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    monkeypatch.setenv("OPENROUTER_MODEL", "meta-llama/llama-3.1-8b-instruct")
    cfg = load_config()
    assert cfg.models["or-cheap"].model == "meta-llama/llama-3.1-8b-instruct"
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = request.read().decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 1}})

    provider = build_providers(cfg)["openrouter"]
    provider.transport = httpx.MockTransport(handler)
    done = asyncio.run(provider.complete(REQ, cfg.models["or-cheap"].model))
    assert done.text == "ok" and done.output_tokens == 1
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["headers"]["authorization"] == "Bearer or-test"
    assert seen["headers"]["x-title"] == "routewise"
    assert seen["headers"]["http-referer"].startswith("https://")
    assert "meta-llama/llama-3.1-8b-instruct" in seen["body"]


def test_openrouter_key_alone_turns_live_mode_on(monkeypatch):
    monkeypatch.delenv("ROUTEWISE_MODE", raising=False)
    assert load_config().resolved_mode() == "demo"
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    cfg = load_config()
    assert cfg.resolved_mode() == "live"
    assert [m for m in cfg.chain("cheap") if cfg.has_key(m)] == ["or-cheap"]


def test_guard_limits_per_ip_and_per_day_and_caps_tokens():
    now = [0.0]
    g = PublicGuard(per_ip=2, window_s=600, daily_cap=3, clock=lambda: now[0])
    assert g.admit("1.1.1.1") is None and g.admit("1.1.1.1") is None
    assert "rate limit" in g.admit("1.1.1.1")
    assert g.admit("2.2.2.2") is None
    assert "daily cap" in g.admit("3.3.3.3")
    now[0] = 700.0
    assert "daily cap" in g.admit("1.1.1.1")  # the window passed, the day did not
    assert g.cap({"max_tokens": 5000})["max_tokens"] == 400
    assert g.cap({})["max_tokens"] == 400


def _body():
    return {"model": "routewise/classify", "temperature": 0,
            "messages": [{"role": "user", "content": "kyc rejected again, uploaded pan 3 times"}]}


def test_public_live_failure_falls_back_to_demo_and_says_so(monkeypatch):
    client = TestClient(app_module.app)
    monkeypatch.setattr(app_module.guard, "enabled", True)
    monkeypatch.setattr(app_module.gateway.cfg, "mode", "live")  # live, but no key works: every call fails
    r = client.post("/v1/chat/completions", json=_body(), headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["routewise"]["mode"] == "demo fallback"
    assert "all_providers_failed" in r.json()["routewise"]["fallback_reason"]
    assert r.headers["x-routewise-mode"] == "demo fallback"


def test_public_rate_limit_answers_from_demo_and_bad_key_is_still_401(monkeypatch):
    client = TestClient(app_module.app)
    monkeypatch.setattr(app_module.guard, "enabled", True)
    monkeypatch.setattr(app_module.guard, "per_ip", 0)
    monkeypatch.setattr(app_module.gateway.cfg, "mode", "live")
    r = client.post("/v1/chat/completions", json=_body(), headers=AUTH)
    assert r.json()["routewise"]["mode"] == "demo fallback"
    assert "rate limit" in r.json()["routewise"]["fallback_reason"]
    bad = client.post("/v1/chat/completions", json=_body(), headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


def test_demo_mode_answers_are_marked_demo():
    r = TestClient(app_module.app).post("/v1/chat/completions", json=_body(), headers=AUTH)
    assert r.json()["routewise"]["mode"] == "demo"
    assert TestClient(app_module.app).get("/api/health").json()["public_demo"]["enabled"] is False
