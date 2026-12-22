"""Deterministic offline provider for demo mode, tests and failure drills.

It answers from the replay store (real recorded answers) when it has one for the request,
otherwise with simple rules. Faults can be switched on per provider name to simulate outages.
"""
from __future__ import annotations

import asyncio
import json
import re

from ..replay import ReplayStore
from .base import ChatRequest, Completion, Provider, ProviderError

# name -> fault mode: "down", "error500", "rate_limited", "slow"
FAULTS: dict[str, str] = {}


def set_fault(name: str, mode: str | None) -> None:
    if mode:
        FAULTS[name] = mode
    else:
        FAULTS.pop(name, None)


def _words(text: str) -> int:
    return len(text.split())


class MockProvider(Provider):
    def __init__(self, name: str, latency_ms: int = 5, replay: ReplayStore | None = None,
                 replay_models: dict[str, str] | None = None, timeout_s: float = 2.0):
        self.name = name
        self.latency_ms = latency_ms
        self.replay = replay
        self.replay_models = replay_models or {}  # mock model name -> real model whose answers to replay
        self.timeout_s = timeout_s
        self.has_key = True

    async def complete(self, req: ChatRequest, model: str) -> Completion:
        fault = FAULTS.get(self.name)
        if fault == "down":
            raise ProviderError("connection refused (fault injected)", retryable=True)
        if fault == "error500":
            raise ProviderError("HTTP 500 (fault injected)", status=500, retryable=True)
        if fault == "rate_limited":
            raise ProviderError("HTTP 429 (fault injected)", status=429, retryable=True, retry_after=0.01)
        if fault == "slow":
            await asyncio.sleep(self.timeout_s + 0.05)
            raise ProviderError(f"timeout after {self.timeout_s}s (fault injected)", retryable=True, timeout=True)
        await asyncio.sleep(self.latency_ms / 1000)

        real_model = self.replay_models.get(model)
        if self.replay and real_model:
            hit = self.replay.get(real_model, req)
            if hit:
                hit.model = model
                return hit
        text = rule_answer(req.messages)
        prompt_tokens = sum(_words(m["content"]) for m in req.messages) * 4 // 3
        return Completion(text=text, model=model, input_tokens=prompt_tokens, output_tokens=_words(text) * 4 // 3)


CATEGORY_WORDS = [
    ("fraud_report", ["fraud", "scam", "did not do", "not me", "unauthori", "phishing", "clicked", "otp", "nikal"]),
    ("refund_status", ["refund"]),
    ("loan_emi", ["emi", "loan", "bounce"]),
    ("kyc", ["kyc"]),
    ("card", ["card", "pin", "कार्ड"]),
    ("account_access", ["login", "log in", "sim", "device"]),
    ("wallet_limit", ["wallet"]),
    ("upi_failed_debit", ["failed", "debited", "deducted", "kat gaya", "upi"]),
]


def _classify(text: str) -> str:
    low = text.lower()
    category = next((c for c, words in CATEGORY_WORDS if any(w in low for w in words)), "other")
    priority = "p1" if category == "fraud_report" else "p2" if category in (
        "upi_failed_debit", "refund_status") else "p3"
    if re.search(r"[\u0900-\u097f]", text):
        language = "hi"
    elif re.search(r"\b(hai|kab|nahi|mera|mere|kiya|bhai|paisa|kat)\b", low):
        language = "hinglish"
    else:
        language = "en"
    return json.dumps({"category": category, "priority": priority, "language": language})


def _extract(text: str) -> str:
    utr = re.search(r"\b(\d{12})\b", text.replace("-", "").replace(" ", " "))
    amount = re.search(r"(?:rs\.?|₹|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:rs|rupees)?", text, re.I)
    vpa = re.search(r"\b[\w.]+@[a-z]+\b", text)
    return json.dumps({
        "utr": utr.group(1) if utr else None,
        "amount_inr": float(amount.group(1).replace(",", "")) if amount else None,
        "txn_date": None,
        "counterparty_vpa": vpa.group(0) if vpa else None,
    })


REPLIES = [
    (["fraud", "did not do", "unauthori", "otp"], "Please freeze your account now from Profile > Security > Freeze account and report it on 1930. Report to us within 3 working days for zero liability."),
    (["refund"], "Merchant refunds reach your account 5 to 7 working days after the merchant processes them."),
    (["failed", "debited", "deducted"], "A failed UPI payment is reversed within T+1 working day. If it is late, we pay Rs 100 per day of delay."),
    (["wallet"], "A full-KYC wallet holds up to Rs 2,00,000."),
    (["card"], "You can freeze or unfreeze your card from Cards > Freeze card."),
]


def _reply(text: str) -> str:
    low = text.lower()
    body = next((r for words, r in REPLIES if any(w in low for w in words)),
                "Thanks for writing in. A specialist will look at this and get back to you.")
    return f"Hi, {body}"


def _summarize(text: str) -> str:
    refs = re.findall(r"\b(?:[A-Z]{2,4}-\d{3,6}|\d{8,14})\b", text)
    first = text.splitlines()[0][:200] if text else ""
    return f"{first} References: {', '.join(dict.fromkeys(refs)) or 'none'}."


def rule_answer(messages: list[dict]) -> str:
    system = " ".join(m["content"] for m in messages if m["role"] == "system")
    user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if system.startswith("You triage"):
        return _classify(user)
    if system.startswith("You extract"):
        return _extract(user)
    if system.startswith("You write replies"):
        return _reply(user)
    if system.startswith("You summarise"):
        return _summarize(user)
    return f"Mock answer to: {user[:120]}"
