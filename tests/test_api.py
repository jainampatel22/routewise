"""The OpenAI-compatible endpoint, in demo mode with the mock provider."""
import json

from fastapi.testclient import TestClient

from routewise.app import app

AUTH = {"Authorization": "Bearer rw-demo-console"}
client = TestClient(app)


def body(route="reply", text="how do I freeze my debit card", **extra):
    return {"model": f"routewise/{route}",
            "messages": [{"role": "system", "content": "You write replies to customers."},
                         {"role": "user", "content": text}], **extra}


def test_non_stream_returns_openai_shape():
    r = client.post("/v1/chat/completions", json=body(), headers=AUTH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["object"] == "chat.completion"
    assert data["choices"][0]["message"]["content"]
    assert data["usage"]["total_tokens"] > 0
    assert data["routewise"]["route"] == "reply"


def test_stream_returns_sse_chunks_and_done():
    with client.stream("POST", "/v1/chat/completions", json=body(stream=True), headers=AUTH) as r:
        assert r.status_code == 200
        lines = [l for l in r.iter_lines() if l.startswith("data:")]
    assert lines[-1] == "data: [DONE]"
    chunks = [json.loads(l[5:]) for l in lines[:-1]]
    assert chunks[0]["object"] == "chat.completion.chunk"
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text
    assert chunks[-1]["usage"]["total_tokens"] > 0


def test_unknown_route_is_400():
    r = client.post("/v1/chat/completions", json=body(route="nope"), headers=AUTH)
    assert r.status_code == 400 and r.json()["error"]["code"] == "unknown_route"


def test_missing_key_is_401():
    r = client.post("/v1/chat/completions", json=body())
    assert r.status_code == 401


def test_bad_messages_is_400():
    r = client.post("/v1/chat/completions", json={"model": "routewise/reply", "messages": []}, headers=AUTH)
    assert r.status_code == 400


def test_models_lists_routes():
    ids = [m["id"] for m in client.get("/v1/models").json()["data"]]
    assert "routewise/reply" in ids and "routewise/default" in ids


def test_hard_request_routes_strong_with_reason():
    r = client.post("/v1/chat/completions", headers=AUTH,
                    json=body(text="someone did an unauthorised fraud debit, RBI complaint coming"))
    rw = r.json()["routewise"]
    assert rw["tier"] == "strong" and rw["decision"]["reason"] == "predicted_hard"
    assert rw["escalation"] == "predicted_hard"


def test_pinned_tier_header_skips_routing():
    r = client.post("/v1/chat/completions", headers={**AUTH, "x-routewise-tier": "cheap"},
                    json=body(text="fraud fraud fraud"))
    rw = r.json()["routewise"]
    assert rw["tier"] == "cheap" and rw["decision"]["reason"] == "pinned" and rw["escalation"] is None


def test_schema_failure_escalates_to_strong(monkeypatch):
    from routewise.providers import mock

    calls = []
    real = mock.rule_answer

    def flaky(messages):
        calls.append(1)
        return "I think it is about KYC." if len(calls) == 1 else real(messages)

    monkeypatch.setattr(mock, "rule_answer", flaky)
    r = client.post("/v1/chat/completions", headers=AUTH, json={
        "model": "routewise/classify",
        "messages": [{"role": "system", "content": "You triage support messages."},
                     {"role": "user", "content": "kyc help please, a question about routing nr 77"}]})
    rw = r.json()["routewise"]
    assert rw["escalation"] == "schema_failure" and rw["tier"] == "strong" and rw["status"] == "ok"
    assert [a["tier"] for a in rw["attempts"]] == ["cheap", "strong"]


def test_default_route_streams_straight_through_and_falls_back_before_first_token():
    from routewise.providers import mock

    mock.set_fault("mock-primary", "down")
    req = {"model": "routewise/default", "stream": True,
           "messages": [{"role": "user", "content": "say something"}]}
    with client.stream("POST", "/v1/chat/completions", json=req, headers=AUTH) as r:
        lines = [l for l in r.iter_lines() if l.startswith("data:")]
    assert lines[-1] == "data: [DONE]"
    first = json.loads(lines[0][5:])
    assert first["model"] == "mock-cheap"  # served by the backup after the primary refused
    text = "".join(json.loads(l[5:])["choices"][0]["delta"].get("content", "") for l in lines[:-1])
    assert text.startswith("Mock answer")
