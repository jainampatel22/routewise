"""Writes the hard sets: evals/hard/cases.jsonl (blind, frozen by SHA-256) and evals/hard-dev/cases.jsonl.

Each case is a support agent's note to the "settle" route plus the facts it states. The expected
answer is computed by policy.py from those facts. Run once; the blind file is then frozen.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from policy import settle  # noqa: E402

E, H = "easy", "hard"

DEV = [
    ("hd01", E, "UPI payment of Rs 640 to a grocery store failed on 21 Dec, money debited, not back yet.",
     {"failed": [{"amount": 640, "date": "2026-12-21"}]}),
    ("hd02", E, "Customer says a duplicate EMI of Rs 3,150 was debited this month. No bounce charge on the loan.",
     {"emi": {"duplicates": [3150]}}),
    ("hd03", E, "Paid Rs 1,000 to Swiggy by UPI on 9 Dec, no cashback credited yet. That is the only payment this month.",
     {"cashback": {"payments": [(1000, True)]}}),
    ("hd04", E, "Minimum-KYC wallet. Balance was Rs 8,200, customer added Rs 2,300 and it went through.",
     {"wallet": {"balance": 8200, "topups": [2300]}}),
    ("hd05", H, "UPI payment of Rs 2,200 failed on Thursday 17 Dec. Money debited and still not back.",
     {"failed": [{"amount": 2200, "date": "2026-12-17"}]}),
    ("hd06", H, "Failed UPI payment of Rs 5,400 on 1 Oct, money came back on 9 Oct. Customer asks what he gets for the delay.",
     {"failed": [{"amount": 5400, "date": "2026-10-01", "back": "2026-10-09"}]}),
    ("hd07", H, "Two failed UPI payments: Rs 800 on Saturday 5 Dec, back on 10 Dec; and Rs 1,350 on 18 Dec, not back yet.",
     {"failed": [{"amount": 800, "date": "2026-12-05", "back": "2026-12-10"}, {"amount": 1350, "date": "2026-12-18"}]}),
    ("hd08", H, "December payments: Zomato Rs 1,200, Amazon Rs 3,000, rent to landlord (a person) Rs 15,000, Nykaa Rs 450, Croma Rs 2,600. Cashback credited so far this month: Rs 24.",
     {"cashback": {"payments": [(1200, True), (3000, True), (15000, False), (450, True), (2600, True)], "credited": 24}}),
    ("hd09", H, "Loan customer: EMI bounce charge of Rs 590 this month, and he paid the EMI 6 days after the due date. Separately, a duplicate EMI of Rs 2,750 was debited in October.",
     {"emi": {"bounce_charge": True, "paid_days_after_due": 6, "duplicates": [2750]}}),
    ("hd10", H, "Minimum-KYC wallet had Rs 5,900. Two top-ups went through: Rs 3,000 and then Rs 2,450. Also a UPI payment of Rs 700 to a pharmacy on 21 Nov failed and came back on 27 Nov.",
     {"wallet": {"balance": 5900, "topups": [3000, 2450]}, "failed": [{"amount": 700, "date": "2026-11-21", "back": "2026-11-27"}]}),
    ("hd11", H, "Failed UPI payment of Rs 9,999 on 26 Nov, still not reversed. Customer is angry.",
     {"failed": [{"amount": 9999, "date": "2026-11-26"}]}),
    ("hd12", H, "EMI bounce charge Rs 590 applied this month, EMI paid 2 days after the due date. A duplicate EMI of Rs 4,100 was also debited this month.",
     {"emi": {"bounce_charge": True, "paid_days_after_due": 2, "duplicates": [4100], "duplicate_same_month": True}}),
]

BLIND = [
    ("h01", E, "UPI payment of Rs 850 to a shop failed on 21 Dec. Money debited, not back yet.",
     {"failed": [{"amount": 850, "date": "2026-12-21"}]}),
    ("h02", E, "Duplicate EMI debit of Rs 4,200 this month. No bounce charge.",
     {"emi": {"duplicates": [4200]}}),
    ("h03", E, "UPI payment of Rs 1,999 failed on 14 Dec, the money came back on 15 Dec. Customer asks if he gets anything.",
     {"failed": [{"amount": 1999, "date": "2026-12-14", "back": "2026-12-15"}]}),
    ("h04", E, "Paid Rs 600 to Zomato by UPI on 5 Dec, no cashback came. Only payment this month.",
     {"cashback": {"payments": [(600, True)]}}),
    ("h05", E, "Minimum-KYC wallet had Rs 9,000. Customer topped up Rs 2,500 and it went through.",
     {"wallet": {"balance": 9000, "topups": [2500]}}),
    ("h06", E, "EMI bounce charge of Rs 590 was applied. Customer paid the EMI 2 days after the due date.",
     {"emi": {"bounce_charge": True, "paid_days_after_due": 2}}),
    ("h07", E, "Customer sent Rs 2,000 to a friend by UPI on 3 Dec and asks where the cashback is.",
     {"cashback": {"payments": [(2000, False)]}}),
    ("h08", E, "UPI payment of Rs 300 failed on 21 Dec and the money came back the same day.",
     {"failed": [{"amount": 300, "date": "2026-12-21", "back": "2026-12-21"}]}),
    ("h09", H, "UPI payment of Rs 3,000 failed on Friday 18 Dec. Money debited, still not back.",
     {"failed": [{"amount": 3000, "date": "2026-12-18"}]}),
    ("h10", H, "Failed UPI payment of Rs 2,400 on Monday 23 Nov. The money came back on 30 Nov.",
     {"failed": [{"amount": 2400, "date": "2026-11-23", "back": "2026-11-30"}]}),
    ("h11", H, "UPI payment of Rs 7,800 failed on 3 Dec and the money is still not back.",
     {"failed": [{"amount": 7800, "date": "2026-12-03"}]}),
    ("h12", H, "Two failed UPI payments: Rs 1,200 on 10 Dec, back on 16 Dec; and Rs 450 on Saturday 19 Dec, not back yet.",
     {"failed": [{"amount": 1200, "date": "2026-12-10", "back": "2026-12-16"}, {"amount": 450, "date": "2026-12-19"}]}),
    ("h13", H, "December UPI payments: Swiggy Rs 1,500, friend Rahul Rs 3,000, Amazon Rs 2,500, BigBasket Rs 499, Myntra Rs 4,000. Cashback credited so far this month: Rs 20.",
     {"cashback": {"payments": [(1500, True), (3000, False), (2500, True), (499, True), (4000, True)], "credited": 20}}),
    ("h14", H, "December merchant payments by UPI: Rs 2,000, Rs 2,000, Rs 1,800 and Rs 900. No cashback credited at all this month.",
     {"cashback": {"payments": [(2000, True), (2000, True), (1800, True), (900, True)]}}),
    ("h15", H, "A duplicate EMI of Rs 5,600 was debited this month, and a bounce charge of Rs 590 was also applied this month. The customer paid that EMI 6 days late.",
     {"emi": {"duplicates": [5600], "bounce_charge": True, "paid_days_after_due": 6, "duplicate_same_month": True}}),
    ("h16", H, "EMI bounce charge of Rs 590 this month. The customer paid the EMI 5 days after the due date. No duplicate debits.",
     {"emi": {"bounce_charge": True, "paid_days_after_due": 5}}),
    ("h17", H, "Minimum-KYC wallet had Rs 6,750. Two top-ups went through: Rs 2,000 and then Rs 3,100.",
     {"wallet": {"balance": 6750, "topups": [2000, 3100]}}),
    ("h18", H, "UPI payment of Rs 999 failed on 21 Dec, not back yet. Also paid Rs 1,250 to Flipkart on 12 Dec and no cashback came; no other payments this month.",
     {"failed": [{"amount": 999, "date": "2026-12-21"}], "cashback": {"payments": [(1250, True)]}}),
    ("h19", H, "Failed UPI payment of Rs 4,500 on Wednesday 16 Dec. The money came back on Monday 21 Dec.",
     {"failed": [{"amount": 4500, "date": "2026-12-16", "back": "2026-12-21"}]}),
    ("h20", H, "UPI payment of Rs 12,000 failed on Thursday 1 Oct. The money came back on 8 Oct.",
     {"failed": [{"amount": 12000, "date": "2026-10-01", "back": "2026-10-08"}]}),
    ("h21", H, "UPI payment of Rs 2,750 failed on 19 Oct during Diwali week. The money came back on 24 Oct.",
     {"failed": [{"amount": 2750, "date": "2026-10-19", "back": "2026-10-24"}]}),
    ("h22", H, "Three failed UPI payments of Rs 300 each, all on Saturday 12 Dec. All three came back on 16 Dec.",
     {"failed": [{"amount": 300, "date": "2026-12-12", "back": "2026-12-16"}] * 3}),
    ("h23", H, "EMI bounce charge of Rs 590 this month; the EMI was paid exactly 3 days after the due date. Also a duplicate EMI of Rs 2,100 was debited in November.",
     {"emi": {"bounce_charge": True, "paid_days_after_due": 3, "duplicates": [2100]}}),
    ("h24", H, "December UPI payments: Rs 700 to a cafe, Rs 820 to a bookshop, Rs 5,000 to his brother. Cashback credited so far this month: Rs 14.",
     {"cashback": {"payments": [(700, True), (820, True), (5000, False)], "credited": 14}}),
    ("h25", H, "Minimum-KYC wallet had Rs 9,600 and the customer added Rs 1,000. Also a UPI payment of Rs 2,000 failed on 15 Dec and came back on 18 Dec.",
     {"wallet": {"balance": 9600, "topups": [1000]}, "failed": [{"amount": 2000, "date": "2026-12-15", "back": "2026-12-18"}]}),
    ("h26", H, "UPI payment of Rs 15,000 failed on 7 Dec. The money came back on 11 Dec.",
     {"failed": [{"amount": 15000, "date": "2026-12-07", "back": "2026-12-11"}]}),
]


def rows(cases):
    out = []
    for cid, difficulty, text, facts in cases:
        want = settle(facts)
        out.append({"id": cid, "route": "settle", "difficulty": difficulty, "input": text,
                    "facts": json.loads(json.dumps(facts)),
                    "rubric": "Expected answer computed by evals/hard/policy.py from the facts.",
                    "checks": {"json_equals": {"total_inr": want["total_inr"],
                                               "needs_specialist": want["needs_specialist"]},
                               "line_sums": want["line_sums"]}})
    return out


def write(path: Path, cases) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows(cases)))


if __name__ == "__main__":
    write(HERE.parent / "hard-dev" / "cases.jsonl", DEV)
    blind = HERE / "cases.jsonl"
    if blind.exists() and "--force" not in sys.argv:
        print("blind hard set already written; not overwriting (it is frozen)")
    else:
        write(blind, BLIND)
        (HERE / "cases.sha256").write_text(hashlib.sha256(blind.read_bytes()).hexdigest() + "\n")
    for f in (HERE.parent / "hard-dev" / "cases.jsonl", blind):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            print(r["id"], r["difficulty"], r["checks"]["json_equals"], r["checks"]["line_sums"])
