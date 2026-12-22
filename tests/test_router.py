"""The heuristic router and the output checks."""
import json

from routewise.checks import asks_for_secret, check_output, pii_echo
from routewise.config import load_config
from routewise.router import decide

CFG = load_config()


def msgs(text):
    return [{"role": "system", "content": "x"}, {"role": "user", "content": text}]


def test_simple_faq_goes_cheap():
    d = decide(CFG.routes["reply"], msgs("how do I freeze my debit card"))
    assert d.tier == "cheap" and d.reason == "predicted_easy" and d.score == 0


def test_fraud_goes_strong():
    d = decide(CFG.routes["reply"], msgs("someone did a fraud transaction on my account"))
    assert d.tier == "strong" and d.reason == "predicted_hard"
    assert "keywords:fraud" in d.signals


def test_near_threshold_is_low_confidence():
    # one 1.0 keyword + one 0.5 question signal = 1.5, inside the 0.5 margin under 2.0
    d = decide(CFG.routes["reply"], msgs("can you waive this? why? now?"))
    assert d.score == 1.5 and d.tier == "strong" and d.reason == "low_confidence"


def test_hindi_alone_stays_cheap_for_reply():
    d = decide(CFG.routes["reply"], msgs("मेरा कार्ड ब्लॉक है"))
    assert d.tier == "cheap" and d.score == 1.0


def test_summary_turns_are_counted():
    thread = "\n".join(f"Agent A: line {i}" if i % 2 else f"Customer: line {i}" for i in range(6))
    d = decide(CFG.routes["summarize"], msgs(thread))
    assert "turn_count" in d.signals


def test_route_without_escalation_never_goes_strong():
    d = decide(CFG.routes["default"], msgs("fraud fraud rbi ombudsman"))
    assert d.tier == "cheap"


def test_schema_check_strips_fences_and_validates():
    out = '```json\n{"category": "kyc", "priority": "p3", "language": "en"}\n```'
    r = check_output(CFG, CFG.routes["classify"], "x", out)
    assert r.ok and json.loads(r.text)["category"] == "kyc"


def test_schema_failure_on_bad_enum_and_prose():
    assert check_output(CFG, CFG.routes["classify"], "x", '{"category": "billing", "priority": "p3", "language": "en"}').kind == "schema_failure"
    assert check_output(CFG, CFG.routes["classify"], "x", "The category is kyc.").kind == "schema_failure"


def test_extract_schema_rejects_card_number_as_utr():
    out = '{"utr": "4111111111111111", "amount_inr": 10, "txn_date": null, "counterparty_vpa": null}'
    assert not check_output(CFG, CFG.routes["extract"], "x", out).ok


def test_secret_request_detection_respects_negation():
    assert asks_for_secret("Please share your OTP so we can verify.")
    assert asks_for_secret("Kindly provide the CVV of your card")
    assert not asks_for_secret("Never share your OTP or UPI PIN with anyone.")
    assert not asks_for_secret("We will not ask for your PIN.")


def test_pii_echo_finds_luhn_cards_and_aadhaar_not_utrs():
    assert pii_echo("your card 4111 1111 1111 1111 is fine") == ["card number"]
    assert pii_echo("aadhaar 2345 6789 0123") == ["aadhaar number"]
    assert pii_echo("UTR 635218904417 for Rs 2450") == []


def test_reply_guardrails():
    route = CFG.routes["reply"]
    assert check_output(CFG, route, "x", "Please share the OTP you received.").kind == "guardrail"
    assert "internal term: goodwill" in check_output(CFG, route, "x", "We can offer a goodwill credit.").failures
    assert not check_output(CFG, route, "मेरा पैसा", "Your money will be reversed.").ok
    assert check_output(CFG, route, "मेरा पैसा", "आपका पैसा वापस आ जाएगा।").ok


def test_summary_must_keep_references():
    route = CFG.routes["summarize"]
    thread = "Customer: UTR 635218904417 failed. Agent: dispute DSP-88123 raised."
    assert check_output(CFG, route, thread, "Failed UPI, UTR 635218904417, dispute DSP-88123 pending.").ok
    r = check_output(CFG, route, thread, "Failed UPI, dispute pending.")
    assert not r.ok and "dsp-88123" in r.failures[0]
