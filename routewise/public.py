"""Cost guard for the public demo (Vercel). The site is public and a live key is someone's money.

On when VERCEL or ROUTEWISE_PUBLIC_DEMO=1 is set, and only matters when the gateway is in live mode:
- per-IP limit: 10 model calls per 10 minutes
- per-instance daily cap: 300 model calls (resets at midnight, Asia/Kolkata)
- max_tokens capped at 400 per request
Over a limit, or if the live call fails, the answer comes from demo mode (recorded answers) and is
marked "demo fallback" with the reason. Every answer says which mode produced it.
"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import ROOT

SEED_DB = ROOT / "deploy" / "demo-seed.db"


def public_demo() -> bool:
    return bool(os.environ.get("VERCEL")) or os.environ.get("ROUTEWISE_PUBLIC_DEMO") == "1"


def prepare_db() -> None:
    """On Vercel only /tmp is writable and instances are short-lived: copy the seeded demo database there."""
    if not os.environ.get("VERCEL"):
        return
    os.environ.setdefault("ROUTEWISE_DB", "/tmp/routewise.db")
    target = Path(os.environ["ROUTEWISE_DB"])
    if not target.exists() and SEED_DB.exists():
        shutil.copyfile(SEED_DB, target)


class PublicGuard:
    def __init__(self, per_ip: int = 10, window_s: float = 600.0, daily_cap: int = 300, max_tokens: int = 400,
                 clock=time.monotonic, tz: str = "Asia/Kolkata"):
        self.enabled = public_demo()
        self.per_ip, self.window_s, self.daily_cap, self.max_tokens = per_ip, window_s, daily_cap, max_tokens
        self.clock = clock
        self.tz = ZoneInfo(tz)
        self.calls: dict[str, deque] = defaultdict(deque)
        self.day = None
        self.today = 0
        self.lock = threading.Lock()

    def admit(self, ip: str) -> str | None:
        """Counts one live call for this IP. Returns None if allowed, else the reason it is not."""
        with self.lock:
            day = dt.datetime.now(self.tz).date()
            if day != self.day:
                self.day, self.today = day, 0
            if self.today >= self.daily_cap:
                return f"daily cap of {self.daily_cap} live calls reached on this instance"
            q = self.calls[ip]
            now = self.clock()
            while q and now - q[0] > self.window_s:
                q.popleft()
            if len(q) >= self.per_ip:
                return f"rate limit: {self.per_ip} live calls per {int(self.window_s / 60)} minutes per IP"
            q.append(now)
            self.today += 1
            return None

    def cap(self, body: dict) -> dict:
        return {**body, "max_tokens": min(int(body.get("max_tokens") or self.max_tokens), self.max_tokens)}

    def describe(self) -> dict:
        return {"enabled": self.enabled, "per_ip": f"{self.per_ip} per {int(self.window_s / 60)} min",
                "daily_cap": self.daily_cap, "max_tokens": self.max_tokens}
