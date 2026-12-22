"""Traces in SQLite, Prometheus metrics, the stats API and the read-only MCP server."""
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

from fastapi.testclient import TestClient

from routewise import stats
from routewise.app import app, gateway
from routewise.providers import mock

ROOT = Path(__file__).resolve().parents[1]
AUTH = {"Authorization": "Bearer rw-demo-console"}
client = TestClient(app)


def ask(text, route="reply", headers=None):
    return client.post("/v1/chat/completions", headers={**AUTH, **(headers or {})}, json={
        "model": f"routewise/{route}",
        "messages": [{"role": "system", "content": "You write replies to customers."},
                     {"role": "user", "content": text}]})


def test_every_request_writes_a_trace_with_masked_preview():
    ask("my card 4111 1111 1111 1111 has a charge I do not know")
    row = client.get("/api/traces?limit=1").json()["traces"][0]
    assert row["route"] == "reply" and row["model"] and row["cost_usd"] > 0
    assert "4111 1111" not in row["preview"] and "•••• 1111" in row["preview"]
    full = client.get(f"/api/traces/{row['id']}").json()
    assert full["attempts"][0]["path"][0]["outcome"] == "ok"


def test_fallback_and_escalation_are_traced_and_counted():
    mock.set_fault("mock-primary", "error500")
    ask("someone did a fraud debit, I will go to the RBI ombudsman")
    mock.set_fault("mock-primary", None)
    gateway.caller.breakers["mock-primary"].success()
    row = client.get("/api/traces?limit=1&only=fallback").json()["traces"][0]
    assert row["fallback"] == 1 and row["escalation"] == "predicted_hard" and row["tier"] == "strong"
    text = client.get("/metrics").text
    assert 'routewise_escalations_total{reason="predicted_hard",route="reply"}' in text
    assert 'routewise_fallbacks_total{route="reply"}' in text
    assert 'routewise_breaker_state{provider="mock-primary"}' in text


def test_errors_are_traced():
    client.post("/v1/chat/completions", headers={"Authorization": "Bearer wrong"},
                json={"model": "routewise/reply", "messages": [{"role": "user", "content": "hi"}]})
    row = client.get("/api/traces?limit=1&only=errors").json()["traces"][0]
    assert row["error_code"] == "invalid_api_key"


def test_stats_summary_has_dashboard_numbers():
    ask("cache this answer please")
    ask("cache this answer please")
    s = client.get("/api/stats").json()
    for field in ("saved_usd", "saved_pct", "p50_ms", "p95_ms", "escalation_rate", "fallback_rate",
                  "cache_hit_rate", "by_route", "breakers"):
        assert field in s
    assert s["cache_hit_rate"] > 0 and s["baseline_usd"] >= s["cost_usd"]


def test_percentile():
    assert stats.percentile([10, 20, 30, 40, 50], 0.5) == 30
    assert abs(stats.percentile(list(range(1, 101)), 0.95) - 95.05) <= 0.1
    assert stats.percentile([], 0.5) == 0.0


def _mcp_call(proc, lines, msg_id, method, params=None):
    msg = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    while True:
        reply = json.loads(lines.get(timeout=30))
        if reply.get("id") == msg_id:
            return reply


def test_mcp_server_reads_traces_and_cannot_write():
    ask("mcp test question")
    env = {**os.environ, "ROUTEWISE_DB": os.environ["ROUTEWISE_DB"]}
    proc = subprocess.Popen([sys.executable, str(ROOT / "mcp" / "routewise_mcp.py")], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(l) for l in proc.stdout], daemon=True).start()
    try:
        init = _mcp_call(proc, lines, 1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                        "clientInfo": {"name": "pytest", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "routewise"
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()
        tools = {t["name"] for t in _mcp_call(proc, lines, 2, "tools/list")["result"]["tools"]}
        assert tools == {"stats_summary", "list_traces", "get_trace"}

        def call(i, name, **args):
            res = _mcp_call(proc, lines, i, "tools/call", {"name": name, "arguments": args})["result"]
            return res, (res.get("structuredContent") or json.loads(res["content"][0]["text"]))

        _, summary = call(3, "stats_summary")
        assert summary["requests"] >= 1
        _, listed = call(4, "list_traces", limit=1)
        trace_id = listed["traces"][0]["id"]
        _, one = call(5, "get_trace", trace_id=trace_id)
        assert one["id"] == trace_id
        bad = _mcp_call(proc, lines, 7, "tools/call", {"name": "get_trace", "arguments": {"trace_id": "nope"}})
        assert bad["result"].get("isError")
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
