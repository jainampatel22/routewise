"""Read-only queries over the traces table, shared by the HTTP API and the MCP server."""
from __future__ import annotations

import json
import re
import sqlite3

TRACE_SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
  id TEXT PRIMARY KEY, ts REAL, key_id TEXT, route TEXT, tier TEXT, model TEXT,
  decision TEXT, score REAL, escalation TEXT, status TEXT, failures TEXT,
  input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL, baseline_usd REAL, latency_ms REAL,
  cache_hit INTEGER, fallback INTEGER, attempts TEXT, error_code TEXT, preview TEXT, answer TEXT
);
CREATE INDEX IF NOT EXISTS traces_ts ON traces (ts);
"""

LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){7,}")


def mask(text: str, limit: int = 160) -> str:
    """Trace previews keep the last 4 digits of long numbers (cards, Aadhaar, UTRs)."""
    masked = LONG_NUMBER.sub(lambda m: "•••• " + re.sub(r"\D", "", m.group(0))[-4:], text)
    return masked[:limit]


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 1)


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def summary(conn: sqlite3.Connection, since: float = 0.0) -> dict:
    rows = _rows(conn, "SELECT route, tier, model, escalation, status, cost_usd, baseline_usd, latency_ms, "
                       "cache_hit, fallback, error_code FROM traces WHERE ts >= ?", (since,))
    served = [r for r in rows if not r["error_code"]]
    called = [r for r in served if not r["cache_hit"]]
    n = len(served) or 1
    cost = sum(r["cost_usd"] or 0 for r in served)
    baseline = sum(r["baseline_usd"] or 0 for r in served)
    routes: dict[str, dict] = {}
    for r in served:
        g = routes.setdefault(r["route"], {"requests": 0, "cheap": 0, "strong": 0, "escalated": 0,
                                           "cost_usd": 0.0, "baseline_usd": 0.0})
        g["requests"] += 1
        g[r["tier"]] = g.get(r["tier"], 0) + 1
        g["escalated"] += 1 if r["escalation"] else 0
        g["cost_usd"] += r["cost_usd"] or 0
        g["baseline_usd"] += r["baseline_usd"] or 0
    latencies = [r["latency_ms"] for r in called]
    return {
        "requests": len(rows),
        "served": len(served),
        "errors": len(rows) - len(served),
        "cost_usd": round(cost, 6),
        "baseline_usd": round(baseline, 6),
        "saved_usd": round(baseline - cost, 6),
        "saved_pct": round(100 * (baseline - cost) / baseline, 1) if baseline else 0.0,
        "p50_ms": percentile(latencies, 0.5),
        "p95_ms": percentile(latencies, 0.95),
        "escalation_rate": round(sum(1 for r in served if r["escalation"]) / n, 3),
        "fallback_rate": round(sum(1 for r in served if r["fallback"]) / n, 3),
        "cache_hit_rate": round(sum(1 for r in served if r["cache_hit"]) / n, 3),
        "needs_review": sum(1 for r in served if r["status"] == "needs_review"),
        "strong_share": round(sum(1 for r in served if r["tier"] == "strong") / n, 3),
        "by_route": routes,
        "error_codes": {c: sum(1 for r in rows if r["error_code"] == c)
                        for c in {r["error_code"] for r in rows if r["error_code"]}},
    }


def list_traces(conn: sqlite3.Connection, limit: int = 50, route: str | None = None,
                only: str | None = None) -> list[dict]:
    where, args = [], []
    if route:
        where.append("route = ?")
        args.append(route)
    if only == "escalated":
        where.append("escalation IS NOT NULL")
    elif only == "fallback":
        where.append("fallback = 1")
    elif only == "needs_review":
        where.append("status = 'needs_review'")
    elif only == "errors":
        where.append("error_code IS NOT NULL")
    sql = ("SELECT id, ts, key_id, route, tier, model, decision, score, escalation, status, input_tokens, "
           "output_tokens, cost_usd, baseline_usd, latency_ms, cache_hit, fallback, error_code, preview FROM traces")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ts DESC LIMIT ?"
    args.append(max(1, min(int(limit), 500)))
    return _rows(conn, sql, tuple(args))


def get_trace(conn: sqlite3.Connection, trace_id: str) -> dict | None:
    rows = _rows(conn, "SELECT * FROM traces WHERE id = ?", (trace_id,))
    if not rows:
        return None
    row = rows[0]
    for field in ("failures", "attempts"):
        row[field] = json.loads(row[field] or "[]")
    return row
