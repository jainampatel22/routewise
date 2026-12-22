"""Mixed traffic: the original blind set (48 everyday support requests) plus the hard blind set
(26 settlement calculations), scored together. Reads evals/results/blind.json and hard.json, which
`run_eval.py` writes, and adds a "mixed" entry to summary.json. No model calls."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from routewise.stats import percentile  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
STRATEGIES = ["always-cheap", "always-strong", "routewise"]


def main() -> None:
    sets = [json.loads((RESULTS / f"{name}.json").read_text()) for name in ("blind", "hard")]
    rows = {s: [r for data in sets for r in data["cases"][s]] for s in STRATEGIES}
    strong_cost = sum(r["cost_usd"] for r in rows["always-strong"])
    mixed = {}
    for s in STRATEGIES:
        rs = rows[s]
        cost = sum(r["cost_usd"] for r in rs)
        fails = [r for r in rs if not r["pass"]]
        mixed[s] = {"cases": len(rs), "passed": sum(r["pass"] for r in rs),
                    "pass_rate": round(sum(r["pass"] for r in rs) / len(rs), 3), "cost_usd": round(cost, 6),
                    "cost_vs_strong": round(cost / strong_cost, 3),
                    "strong_share": round(sum(r["tier"] == "strong" for r in rs) / len(rs), 3),
                    "failed_silent": sum(1 for r in fails if r["status"] != "needs_review"),
                    "failed_flagged": sum(1 for r in fails if r["status"] == "needs_review"),
                    "escalated": sum(1 for r in rs if r["escalation"]), "errors": sum(1 for r in rs if r["error"]),
                    "p50_ms": percentile([r["latency_ms"] for r in rs if r["latency_ms"]], 0.5),
                    "p95_ms": percentile([r["latency_ms"] for r in rs if r["latency_ms"]], 0.95),
                    "by_route": {route: f"{sum(r['pass'] for r in rs if r['route'] == route)}/"
                                        f"{sum(1 for r in rs if r['route'] == route)}"
                                 for route in dict.fromkeys(r["route"] for r in rs)}}
    path = RESULTS / "summary.json"
    summary = json.loads(path.read_text())
    summary["mixed"] = mixed
    path.write_text(json.dumps(summary, indent=1))
    print(f"mixed traffic ({mixed['routewise']['cases']} cases: blind 48 + hard 26)")
    for s in STRATEGIES:
        m = mixed[s]
        print(f"{s:<14} {m['passed']:>3}/{m['cases']}  ${m['cost_usd']:.6f}  {m['cost_vs_strong']:.3f} of strong"
              f"  strong share {m['strong_share']:.2f}  silent fails {m['failed_silent']}")


if __name__ == "__main__":
    main()
