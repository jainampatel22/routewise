"""Failure drill: kill the primary provider in the middle of steady traffic, then bring it back.

Runs the real gateway in demo mode (primary = mock-primary, backup = mock-backup), in-process,
with real time and a 5 s breaker cooldown so the whole drill takes about 30 s. Traffic is the
dev and blind eval prompts, one request every 0.25 s.

  python drills/kill_primary.py                  # writes docs/drill/timeline-down.json and prints a summary
  python drills/kill_primary.py --fault slow     # the primary hangs instead of refusing
  python drills/kill_primary.py --db data/routewise.db   # also leaves the traces for the dashboard
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
os.environ["ROUTEWISE_MODE"] = "demo"

from run_eval import load_cases, request_body  # noqa: E402

from routewise.config import load_config  # noqa: E402
from routewise.gateway import Gateway, GatewayError  # noqa: E402
from routewise.providers import mock  # noqa: E402

KILL_AT, RESTORE_AT, TOTAL, GAP_S = 20, 55, 90, 0.25


async def drill(db: str, fault: str) -> dict:
    cfg = copy.deepcopy(load_config())
    cfg.reliability.breaker.cooldown_s = 5.0
    for route in cfg.routes.values():  # every request must reach a provider, or the drill proves nothing
        route.cache = False
    gw = Gateway(cfg, db_path=db)
    cases = load_cases("dev") + load_cases("blind")
    timeline, started = [], time.monotonic()
    for n in range(TOTAL):
        if n == KILL_AT:
            mock.set_fault("mock-primary", fault)
        if n == RESTORE_AT:
            mock.set_fault("mock-primary", None)
        body = request_body(cases[n % len(cases)])  # recorded Gemini answers, cache off
        t0 = time.perf_counter()
        try:
            result = await gw.handle(body, "rw-demo-console")
            rw = result.body["routewise"]
            path = [step for a in rw["attempts"] for step in a["path"]]
            served, outcome = rw["model"], "ok"
        except GatewayError as err:
            path, served, outcome = [], None, err.code
        timeline.append({
            "n": n, "t_s": round(time.monotonic() - started, 2), "primary": "down" if KILL_AT <= n < RESTORE_AT else "up",
            "served_by": served, "outcome": outcome, "latency_ms": round((time.perf_counter() - t0) * 1000),
            "breaker": gw.caller.breakers["mock-primary"].state,
            "path": [f"{p['model']}: {p['outcome']}" for p in path],
        })
        await asyncio.sleep(GAP_S)
    mock.set_fault("mock-primary", None)
    transitions = [{"t_s": round(ts - (time.time() - (time.monotonic() - started)), 2), "state": state}
                   for ts, state in gw.caller.breakers["mock-primary"].transitions]
    return {"timeline": timeline, "breaker_transitions": transitions}


def summarise(result: dict) -> dict:
    tl = result["timeline"]
    down = [r for r in tl if r["primary"] == "down"]
    failed = [r for r in tl if r["outcome"] != "ok"]
    paid_retries = [r for r in down if any("failed" in p for p in r["path"])]
    skipped = [r for r in down if any("breaker open" in p for p in r["path"])]
    after = [r for r in tl if r["primary"] == "up" and r["n"] >= RESTORE_AT]
    back = next((r for r in after if r["served_by"] in ("mock-cheap", "mock-strong")
                 and not any("backup" in p for p in r["path"])), None)
    lat = sorted(r["latency_ms"] for r in down)
    return {
        "requests": len(tl), "failed_requests": len(failed),
        "requests_while_primary_down": len(down),
        "served_by_backup_while_down": sum(1 for r in down if r["outcome"] == "ok"),
        "requests_that_paid_retries": len(paid_retries),
        "requests_that_skipped_primary_fast": len(skipped),
        "max_latency_while_down_ms": lat[-1] if lat else 0,
        "median_latency_while_down_ms": lat[len(lat) // 2] if lat else 0,
        "first_request_on_primary_after_restore": back["n"] if back else None,
        "seconds_from_restore_to_primary": round(back["t_s"] - after[0]["t_s"], 2) if back else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="SQLite file for the traces (default: a temp file)")
    ap.add_argument("--fault", choices=["down", "slow"], default="down",
                    help="down: connection refused. slow: the primary hangs until the timeout")
    ap.add_argument("--tag", default="", help="suffix for the timeline file name")
    args = ap.parse_args()
    db = args.db or str(Path(tempfile.mkdtemp()) / "drill.db")
    result = asyncio.run(drill(db, args.fault))
    summary = summarise(result)
    if not args.db:  # a run into the dashboard database (make seed) does not replace the documented drill
        out = ROOT / "docs" / "drill"
        out.mkdir(parents=True, exist_ok=True)
        name = f"timeline-{args.fault}{'-' + args.tag if args.tag else ''}.json"
        (out / name).write_text(json.dumps({"fault": args.fault, "summary": summary, **result}, indent=1))
    print(f"{'n':>3} {'t_s':>6} {'primary':>7} {'breaker':>9} {'served_by':>18} {'ms':>6}  path")
    for r in result["timeline"]:
        if r["n"] in range(KILL_AT - 2, KILL_AT + 4) or r["n"] in range(RESTORE_AT - 2, RESTORE_AT + 26) \
                or r["breaker"] != "closed" and r["n"] % 5 == 0:
            print(f"{r['n']:>3} {r['t_s']:>6} {r['primary']:>7} {r['breaker']:>9} {str(r['served_by']):>18} "
                  f"{r['latency_ms']:>6}  {' > '.join(r['path'])}")
    print("\nbreaker transitions:", ", ".join(f"{t['state']} at {t['t_s']}s" for t in result["breaker_transitions"]))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
