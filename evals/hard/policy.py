"""Reference calculator for the settlement rules in evals/prompts/settle.md.

The expected answer of every hard case comes from this code applied to the facts written next to
the case, never from a model. It is not used by the gateway or the router.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

TODAY = dt.date(2026, 12, 22)
HOLIDAYS = {dt.date(2026, 10, 2), dt.date(2026, 10, 20), dt.date(2026, 11, 24), dt.date(2026, 12, 25)}


def d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def working_day_after(day: dt.date) -> dt.date:
    nxt = day + dt.timedelta(days=1)
    while nxt.weekday() >= 5 or nxt in HOLIDAYS:
        nxt += dt.timedelta(days=1)
    return nxt


def settle(facts: dict) -> dict:
    lines: dict[str, float] = defaultdict(float)
    for p in facts.get("failed", []):
        due = working_day_after(d(p["date"]))
        back = d(p["back"]) if p.get("back") else None
        if back is None:
            lines["reversal"] += p["amount"]
        late_days = max(0, ((back or TODAY) - due).days)
        lines["late_compensation"] += min(100 * late_days, 1500)
    emi = facts.get("emi", {})
    for amount in emi.get("duplicates", []):
        lines["emi_refund"] += amount
    if emi.get("bounce_charge"):
        paid_late = emi.get("paid_days_after_due")
        if (paid_late is not None and paid_late <= 3) or emi.get("duplicate_same_month"):
            lines["charge_refund"] += 590
    cb = facts.get("cashback")
    if cb:
        earned = sum(min(0.02 * amt, 40) for amt, merchant in cb["payments"] if merchant and amt >= 500)
        lines["cashback"] += max(0.0, round(min(earned, 120) - cb.get("credited", 0), 2))
    w = facts.get("wallet")
    if w:
        bal = w["balance"] + sum(w["topups"])
        lines["wallet_excess"] += max(0, bal - 10000)
    out = {k: round(v, 2) for k, v in lines.items() if round(v, 2) > 0}
    total = round(sum(out.values()), 2)
    return {"line_sums": out, "total_inr": total, "needs_specialist": total > 5000}
