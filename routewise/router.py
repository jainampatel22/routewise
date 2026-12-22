"""A cheap heuristic that guesses how hard a request is, before any model is called.

Each route lists weighted signals in the YAML policy. The score is the sum of the signals that fire.
At or above the threshold the request goes straight to the strong tier. Just below it (within the
margin) the guess is not trusted either, so it also goes strong. Everything else tries the cheap tier.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import RouteConfig, Signal

DEVANAGARI = re.compile(r"[\u0900-\u097f]")
SPEAKER_LINE = re.compile(r"^\s*[A-Z][\w .()]{0,40}:", re.M)
NUMBER = re.compile(r"\d[\d,.]*")


@dataclass
class Decision:
    tier: str
    score: float
    confidence: float
    reason: str  # "predicted_easy", "predicted_hard" or "low_confidence"
    signals: list[str] = field(default_factory=list)


def _fires(sig: Signal, text: str, low: str, turns: int) -> bool:
    if sig.type == "keywords":
        return any(w.lower() in low for w in sig.words)
    if sig.type == "long_input":
        return len(text.split()) > sig.over
    if sig.type == "question_count":
        return text.count("?") > sig.over
    if sig.type == "devanagari":
        return bool(DEVANAGARI.search(text))
    if sig.type == "shouting":
        caps = [w for w in re.findall(r"[A-Za-z]{3,}", text) if w.isupper()]
        return len(caps) >= 2 or "!!" in text
    if sig.type == "number_count":
        return len(NUMBER.findall(text)) > sig.over
    if sig.type == "turn_count":
        return turns > sig.over
    return False


def user_text(messages: list[dict]) -> str:
    return "\n".join(m["content"] for m in messages if m["role"] == "user")


def decide(route: RouteConfig, messages: list[dict]) -> Decision:
    text = user_text(messages)
    low = text.lower()
    turns = max(len(SPEAKER_LINE.findall(text)), sum(1 for m in messages if m["role"] != "system"))
    fired = [s for s in route.router.signals if _fires(s, text, low, turns)]
    score = round(sum(s.weight for s in fired), 2)
    names = [s.type + (f":{next(w for w in s.words if w.lower() in low)}" if s.type == "keywords" else "")
             for s in fired]
    threshold, margin = route.router.threshold, route.router.margin
    if score >= threshold and "predicted_hard" in route.escalate_on:
        return Decision("strong", score, min(1.0, score / threshold - 0.5), "predicted_hard", names)
    if score >= threshold - margin and "low_confidence" in route.escalate_on:
        return Decision("strong", score, round((threshold - score) / threshold, 2), "low_confidence", names)
    return Decision("cheap", score, round(1 - score / threshold, 2) if threshold else 1.0, "predicted_easy", names)
