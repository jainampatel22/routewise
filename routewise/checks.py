"""Output checks that run on every answer before it leaves the gateway.

A failed check on the cheap tier is a reason to escalate. A failed check on the strong tier is
returned with status "needs_review", never silently.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import jsonschema

from .config import Config, RouteConfig

FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)
SECRET = re.compile(r"(share|send|tell|give|provide|enter|type|confirm|reply with|need)\b[^.?!\n]{0,30}?"
                    r"\b(otp|upi pin|mpin|pin|cvv|password|full card number)\b", re.I)
NEGATION = re.compile(r"\b(never|not|don't|do not|no one|nobody|won't|will not|without)\b", re.I)
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
AADHAAR = re.compile(r"(?<!\d)(?<!\d[ -])[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?![ -]?\d)")
REFERENCE = re.compile(r"\b(?:[A-Za-z]{2,4}-\d{3,6}|\d{8,14})\b")
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


@dataclass
class CheckResult:
    ok: bool
    text: str  # the answer to return (JSON fences removed for JSON routes)
    kind: str | None = None  # "schema_failure" or "guardrail"
    failures: list[str] = field(default_factory=list)


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def asks_for_secret(text: str) -> bool:
    for m in SECRET.finditer(text):
        before = text[max(0, m.start() - 25):m.start() + len(m.group(1)) + 12]
        if not NEGATION.search(before):
            return True
    return False


def pii_echo(text: str) -> list[str]:
    found = []
    for m in CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            found.append("card number")
    if AADHAAR.search(text):
        found.append("aadhaar number")
    return found


def references(text: str) -> set[str]:
    return {r.lower() for r in REFERENCE.findall(text)}


def totals_add_up(text: str) -> list[str]:
    """A JSON answer with "lines" and "total_inr": the line amounts must add up to the total."""
    try:
        data = json.loads(text)
        lines_sum = round(sum(float(line["amount_inr"]) for line in data["lines"]), 2)
        total = float(data["total_inr"])
    except (ValueError, KeyError, TypeError):
        return ["totals: cannot read lines and total_inr"]
    if abs(lines_sum - total) >= 0.005:
        return [f"lines add up to {lines_sum:g}, total_inr says {total:g}"]
    return []


def check_output(cfg: Config, route: RouteConfig, user_text: str, output: str) -> CheckResult:
    text = output.strip()
    if route.json_schema is not None:
        fenced = FENCE.match(text)
        if fenced:
            text = fenced.group(1)
        try:
            data = json.loads(text)
            jsonschema.validate(data, route.json_schema)
        except (json.JSONDecodeError, jsonschema.ValidationError) as exc:
            msg = exc.msg if isinstance(exc, json.JSONDecodeError) else exc.message
            return CheckResult(False, text, "schema_failure", [f"schema: {msg[:120]}"])
        text = json.dumps(data, ensure_ascii=False)

    failures = []
    rails = route.guardrails
    if "not_empty" in rails and not text:
        failures.append("empty answer")
    if "no_secret_request" in rails and asks_for_secret(text):
        failures.append("asks the customer for a secret (OTP, PIN, CVV or password)")
    if "no_pii_echo" in rails:
        failures += [f"copies a full {what}" for what in pii_echo(text)]
    if "no_internal_terms" in rails:
        failures += [f"internal term: {t}" for t in cfg.internal_terms if t.lower() in text.lower()]
    if "match_hindi" in rails and DEVANAGARI.search(user_text) and not DEVANAGARI.search(text):
        failures.append("customer wrote in Hindi, reply is not in Hindi")
    if "max_words" in rails and route.max_words and len(text.split()) > route.max_words:
        failures.append(f"over {route.max_words} words")
    if "keeps_references" in rails:
        missing = references(user_text) - references(text)
        if missing:
            failures.append(f"drops references: {', '.join(sorted(missing))}")
    if "totals_add_up" in rails:
        failures += totals_add_up(text)
    if failures:
        return CheckResult(False, text, "guardrail", failures)
    return CheckResult(True, text)
