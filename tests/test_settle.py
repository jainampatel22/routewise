"""The settle route: arithmetic check, router signals, the reference calculator and the frozen hard set."""
import hashlib
import json
import sys
from pathlib import Path

from routewise.checks import check_output, totals_add_up
from routewise.config import load_config
from routewise.router import decide

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "evals" / "hard"))

from policy import settle, working_day_after, d  # noqa: E402
from scoring import score_case  # noqa: E402


def msgs(text):
    return [{"role": "user", "content": text}]


def test_totals_must_add_up():
    ok = '{"lines": [{"type": "reversal", "amount_inr": 300}, {"type": "late_compensation", "amount_inr": 100}], "total_inr": 400, "needs_specialist": false}'
    bad = ok.replace('"total_inr": 400', '"total_inr": 500')
    assert totals_add_up(ok) == []
    assert "lines add up to 400" in totals_add_up(bad)[0]


def test_settle_check_escalates_wrong_total_and_bad_type():
    cfg = load_config()
    route = cfg.routes["settle"]
    bad = '{"lines": [{"type": "reversal", "amount_inr": 300}], "total_inr": 450, "needs_specialist": false}'
    res = check_output(cfg, route, "x", bad)
    assert not res.ok and res.kind == "guardrail"
    wrong_type = '{"lines": [{"type": "goodwill", "amount_inr": 200}], "total_inr": 200, "needs_specialist": false}'
    assert check_output(cfg, route, "x", wrong_type).kind == "schema_failure"


def test_router_sends_date_math_strong_and_single_facts_cheap():
    route = load_config().routes["settle"]
    assert decide(route, msgs("UPI payment of Rs 640 failed on 21 Dec, not back yet.")).tier == "strong"
    assert decide(route, msgs("Paid Rs 1,000 to Swiggy by UPI on 9 Dec, no cashback credited.")).tier == "cheap"
    assert decide(route, msgs("Payments: Rs 1,200, Rs 3,000, Rs 450 and Rs 2,600. Credited Rs 24.")).tier == "strong"


def test_reference_calculator_working_days_and_caps():
    assert working_day_after(d("2026-12-18")) == d("2026-12-21")  # Friday -> Monday
    assert working_day_after(d("2026-11-23")) == d("2026-11-25")  # skips the 24 Nov holiday
    assert working_day_after(d("2026-12-24")) == d("2026-12-28")  # skips Christmas and the weekend
    out = settle({"failed": [{"amount": 7800, "date": "2026-12-03"}]})
    assert out["line_sums"] == {"reversal": 7800, "late_compensation": 1500} and out["needs_specialist"]
    cb = settle({"cashback": {"payments": [(2000, True)] * 4, "credited": 0}})
    assert cb["total_inr"] == 120  # 4 x Rs 40, capped at Rs 120 a month


def test_line_sums_scoring():
    case = {"route": "settle", "checks": {"json_equals": {"total_inr": 400, "needs_specialist": False},
                                          "line_sums": {"late_compensation": 400}}}
    good = '{"lines": [{"type": "late_compensation", "amount_inr": 400}], "total_inr": 400, "needs_specialist": false}'
    extra = '{"lines": [{"type": "late_compensation", "amount_inr": 400}, {"type": "reversal", "amount_inr": 1}], "total_inr": 400, "needs_specialist": false}'
    assert score_case(case, good) == []
    assert score_case(case, extra) == ["reversal: got 1, want 0"]


def test_hard_blind_set_is_frozen_and_matches_the_calculator():
    path = ROOT / "evals" / "hard" / "cases.jsonl"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (path.parent / "cases.sha256").read_text().strip()
    for line in path.read_text().splitlines():
        case = json.loads(line)
        facts = case["facts"]
        if "cashback" in facts:
            facts["cashback"]["payments"] = [tuple(p) for p in facts["cashback"]["payments"]]
        want = settle(facts)
        assert case["checks"]["line_sums"] == want["line_sums"]
        assert case["checks"]["json_equals"]["total_inr"] == want["total_inr"]
