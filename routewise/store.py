"""SQLite for everything the gateway remembers: spend per key, the exact cache, idempotency keys."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .stats import TRACE_SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS spend (key_id TEXT, day TEXT, usd REAL, requests INTEGER,
                                  PRIMARY KEY (key_id, day));
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, response TEXT, created REAL);
CREATE TABLE IF NOT EXISTS idempotency (key_id TEXT, idem_key TEXT, body_hash TEXT, status TEXT,
                                        response TEXT, created REAL, PRIMARY KEY (key_id, idem_key));
"""


class Store:
    def __init__(self, path: str | Path, timezone: str = "Asia/Kolkata"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.tz = ZoneInfo(timezone)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA + TRACE_SCHEMA)

    def execute(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.db.execute(sql, args)

    def query(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # Budget: spend is counted per key per calendar day in the customer's timezone.
    def today(self) -> str:
        return datetime.now(self.tz).strftime("%Y-%m-%d")

    def spent_today(self, key_id: str) -> float:
        rows = self.query("SELECT usd FROM spend WHERE key_id=? AND day=?", (key_id, self.today()))
        return rows[0]["usd"] if rows else 0.0

    def add_spend(self, key_id: str, usd: float) -> None:
        self.execute("INSERT INTO spend VALUES (?, ?, ?, 1) ON CONFLICT(key_id, day) DO UPDATE SET "
                     "usd = usd + excluded.usd, requests = requests + 1", (key_id, self.today(), usd))

    # Exact cache.
    def cache_get(self, key: str, ttl_s: int) -> dict | None:
        rows = self.query("SELECT response, created FROM cache WHERE key=?", (key,))
        if not rows or time.time() - rows[0]["created"] > ttl_s:
            return None
        return json.loads(rows[0]["response"])

    def cache_put(self, key: str, response: dict) -> None:
        self.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                     (key, json.dumps(response, ensure_ascii=False), time.time()))

    # Idempotency: a pending row is claimed before the call, so a concurrent retry gets a 409.
    def idem_claim(self, key_id: str, idem_key: str, body_hash: str, ttl_s: int) -> tuple[str, dict | None]:
        with self.lock:
            self.db.execute("DELETE FROM idempotency WHERE created < ?", (time.time() - ttl_s,))
            row = self.db.execute("SELECT * FROM idempotency WHERE key_id=? AND idem_key=?",
                                  (key_id, idem_key)).fetchone()
            if row is None:
                self.db.execute("INSERT INTO idempotency VALUES (?, ?, ?, 'pending', NULL, ?)",
                                (key_id, idem_key, body_hash, time.time()))
                return "new", None
            if row["body_hash"] != body_hash:
                return "mismatch", None
            if row["status"] == "pending":
                return "in_progress", None
            return "replay", json.loads(row["response"])

    def idem_finish(self, key_id: str, idem_key: str, response: dict) -> None:
        self.execute("UPDATE idempotency SET status='done', response=? WHERE key_id=? AND idem_key=?",
                     (json.dumps(response, ensure_ascii=False), key_id, idem_key))

    def idem_release(self, key_id: str, idem_key: str) -> None:
        self.execute("DELETE FROM idempotency WHERE key_id=? AND idem_key=? AND status='pending'",
                     (key_id, idem_key))
