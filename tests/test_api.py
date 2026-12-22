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
