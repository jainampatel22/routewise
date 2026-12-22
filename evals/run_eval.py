"""Compare three strategies on a case set, through the real gateway code path:

  always-cheap   every request pinned to the cheap tier (gemini-3.5-flash-lite, reasoning_effort none)
  always-strong  every request pinned to the strong tier (the same model, thinking: reasoning_effort high)
  routewise      the router, checks and escalation decide

Model answers come from evals/cache/ (real Gemini answers recorded earlier), so this runs offline
and gives the same numbers every time. With --record and GEMINI_API_KEY set, missing answers are
fetched from Gemini, paced for the free tier, capped by --max-live-calls, and saved to the cache.

  python evals/run_eval.py --set dev
  python evals/run_eval.py --set blind --record --max-live-calls 100
  python evals/run_eval.py --set dev --bug no-checks     (seeded bug: must score lower)
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from scoring import score_case  # noqa: E402

from routewise import checks as gateway_checks  # noqa: E402
from routewise import gateway as gateway_module  # noqa: E402
from routewise import router as router_module  # noqa: E402
from routewise.config import load_config  # noqa: E402
from routewise.gateway import Gateway, GatewayError  # noqa: E402
from routewise.providers.base import ChatRequest, Completion, Provider, ProviderError  # noqa: E402
from routewise.providers.openai_compat import GeminiProvider  # noqa: E402
from routewise.replay import ReplayStore  # noqa: E402
from routewise.stats import percentile  # noqa: E402

PROMPTS = ROOT / "evals" / "prompts"
RESULTS = ROOT / "evals" / "results"
CACHE = ROOT / "evals" / "cache"
LIVE_LOG = RESULTS / "live_calls.json"
MAX_TOKENS = {"classify": 200, "extract": 200, "reply": 400, "summarize": 200, "settle": 300}
STRATEGIES = ["always-cheap", "always-strong", "routewise"]
BUGS = ("no-checks", "router-always-cheap", "router-always-strong")

# Fixed before the blind set was run. routewise must stay within 2 cases of always-strong, cost at
# most half of always-strong, and fail silently no more often than always-cheap.
GATES = {
    "quality": lambda s: s["routewise"]["passed"] >= s["always-strong"]["passed"] - 2,
    "cost": lambda s: s["routewise"]["cost_vs_strong"] <= 0.5,
    "silent_failures": lambda s: s["routewise"]["failed_silent"] <= s["always-cheap"]["failed_silent"],
}


def load_cases(name: str) -> list[dict]:
    path = ROOT / "evals" / name / "cases.jsonl"
    if name in ("blind", "hard"):
        want = (path.parent / "cases.sha256").read_text().strip()
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        if got != want:
            raise SystemExit(f"blind set changed since it was frozen (sha256 {got[:12]} != {want[:12]})")
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def request_body(case: dict) -> dict:
    system = (PROMPTS / f"{case['route']}.md").read_text()
    return {"model": f"routewise/{case['route']}", "temperature": 0, "max_tokens": MAX_TOKENS[case["route"]],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": case["input"]}]}


class LiveLog:
    """Counts every real Gemini call across runs, so the README can state the exact number."""

    def __init__(self):
        self.data = json.loads(LIVE_LOG.read_text()) if LIVE_LOG.exists() else {"calls": [], "busy_retries": 0}

    def add(self, model: str, status: str, latency_ms: float) -> None:
        self.data["calls"].append({"model": model, "status": status, "latency_ms": round(latency_ms),
                                   "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        self.save()

    def save(self) -> None:
        RESULTS.mkdir(parents=True, exist_ok=True)
        LIVE_LOG.write_text(json.dumps(self.data, indent=1))

    @property
    def count(self) -> int:
        return len(self.data["calls"]) + self.data.get("probe_calls", 0)


class RecordedGemini(Provider):
    """Answers from the recorded cache. In record mode, misses go to real Gemini (paced, capped)."""

    def __init__(self, record: bool, max_live_calls: int, pace_s: float):
        self.name = "gemini"
        self.store = ReplayStore(CACHE)
        self.live = GeminiProvider(timeout_s=90)
        self.record = record
        self.max_live_calls = max_live_calls
        self.pace_s = pace_s
        self.log = LiveLog()
        self.calls_this_run = 0
        self.latencies: list[float] = []  # recorded model latency of each answer served
        self.last_call = 0.0

    async def complete(self, req: ChatRequest, model: str) -> Completion:
        hit = self.store.get(model, req)
        if hit:
            self.latencies.append(hit.meta.get("latency_ms") or 0.0)
            return hit
        if not self.record:
            raise ProviderError(f"no recorded answer for {model}; run with --record", retryable=False)
        if self.calls_this_run >= self.max_live_calls:
            raise ProviderError("live call cap reached for this run", retryable=False)
        for _ in range(4):
            wait = self.pace_s - (time.monotonic() - self.last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self.last_call = time.monotonic()
            started = time.perf_counter()
            self.calls_this_run += 1
            try:
                done = await self.live.complete(req, model)
            except ProviderError as err:
                ms = (time.perf_counter() - started) * 1000
                self.log.add(model, err.kind, ms)
                busy = err.status == 429 or (err.status or 0) >= 500
                if busy and self.calls_this_run < self.max_live_calls:
                    delay = min(err.retry_after or 30.0, 90.0)
                    print(f"  {err.status} from {model}, waiting {delay:.0f}s", flush=True)
                    self.log.data["busy_retries"] += 1
                    await asyncio.sleep(delay)
                    continue
                raise
            ms = (time.perf_counter() - started) * 1000
            self.log.add(model, "ok", ms)
            self.store.put(model, req, done, ms)
            self.latencies.append(ms)
            return done
        raise ProviderError("still rate limited after 4 tries", status=429, retryable=False)


def eval_config():
    """The customer config with Gemini only in the chains, so every answer is a recorded Gemini answer."""
    cfg = copy.deepcopy(load_config())
    cfg.mode = "live"
    cfg.tiers["cheap"].live = ["flash-lite"]
    cfg.tiers["strong"].live = ["flash-lite-think"]
    cfg.providers["gemini"].api_key_env = "ROUTEWISE_EVAL_RECORDED"
    os.environ["ROUTEWISE_EVAL_RECORDED"] = "1"
    cfg.reliability.retries = 0
    cfg.providers["gemini"].timeout_s = 900  # the recorder waits out 429s itself
    return cfg


def apply_bug(bug: str | None):
    if bug == "no-checks":
        ok = gateway_checks.CheckResult
        gateway_module.check_output = lambda cfg, route, user, out: ok(True, out.strip())
    elif bug == "router-always-strong":
        real_strong = router_module.decide

        def strong(route, messages):
            d = real_strong(route, messages)
            return router_module.Decision("strong", d.score, d.confidence, "predicted_hard", d.signals)
        gateway_module.decide = strong
    elif bug == "router-always-cheap":
        real = router_module.decide

        def cheap(route, messages):
            d = real(route, messages)
            return router_module.Decision("cheap", d.score, d.confidence, "predicted_easy", d.signals)
        gateway_module.decide = cheap


async def run_strategy(strategy: str, cases: list[dict], provider: RecordedGemini) -> list[dict]:
    db = Path(tempfile.mkdtemp()) / "eval.db"
    gw = Gateway(eval_config(), db_path=db)
    gw.providers["gemini"] = provider
    tier = {"always-cheap": "cheap", "always-strong": "strong"}.get(strategy)
    rows = []
    for case in cases:
        before = len(provider.latencies)
        try:
            result = await gw.handle(request_body(case), "rw-demo-console", tier_header=tier)
            body = result.body
            output, rw = body["choices"][0]["message"]["content"], body["routewise"]
            usage = body["usage"]
        except GatewayError as err:
            output, rw, usage = None, {"error": f"{err.code}: {err}"}, {}
        failed = score_case(case, output)
        rows.append({
            "id": case["id"], "route": case["route"], "pass": not failed, "failed": failed,
            "output": output, "tier": rw.get("tier"), "escalation": rw.get("escalation"),
            "status": rw.get("status"), "gateway_failures": rw.get("failures", []),
            "cost_usd": rw.get("cost_usd", 0.0), "latency_ms": round(sum(provider.latencies[before:]), 1),
            "error": rw.get("error"), "decision": rw.get("decision"),
            "input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0),
        })
    return rows


def summarise(rows: list[dict], strong_cost: float) -> dict:
    n = len(rows)
    passed = sum(r["pass"] for r in rows)
    cost = sum(r["cost_usd"] for r in rows)
    lat = [r["latency_ms"] for r in rows if r["latency_ms"]]
    fails = [r for r in rows if not r["pass"]]
    return {
        "cases": n, "passed": passed, "pass_rate": round(passed / n, 3),
        "cost_usd": round(cost, 6), "cost_vs_strong": round(cost / strong_cost, 3) if strong_cost else None,
        "p50_ms": percentile(lat, 0.5), "p95_ms": percentile(lat, 0.95),
        "strong_share": round(sum(r["tier"] == "strong" for r in rows) / n, 3),
        "escalated": sum(1 for r in rows if r["escalation"]),
        "errors": sum(1 for r in rows if r["error"]),
        "failed_flagged": sum(1 for r in fails if r["status"] == "needs_review"),
        "failed_silent": sum(1 for r in fails if r["status"] != "needs_review"),
        "by_route": {route: f"{sum(r['pass'] for r in rows if r['route'] == route)}/"
                            f"{sum(1 for r in rows if r['route'] == route)}"
                     for route in dict.fromkeys(r["route"] for r in rows)},
    }


def print_table(set_name: str, summary: dict) -> None:
    print(f"\n{set_name} set ({summary['always-cheap']['cases']} cases), Gemini answers from evals/cache/\n")
    print(f"{'strategy':<14} {'pass':>7} {'rate':>6} {'cost USD':>10} {'vs strong':>9} {'p50 ms':>7} "
          f"{'p95 ms':>7} {'strong':>7} {'flagged':>8} {'silent':>7}")
    for s in STRATEGIES:
        r = summary[s]
        print(f"{s:<14} {r['passed']:>3}/{r['cases']:<3} {r['pass_rate']:>6.3f} {r['cost_usd']:>10.6f} "
              f"{r['cost_vs_strong']:>9.3f} {r['p50_ms']:>7.0f} {r['p95_ms']:>7.0f} {r['strong_share']:>7.2f} "
              f"{r['failed_flagged']:>8} {r['failed_silent']:>7}")
    print("\nper route: " + "; ".join(f"{s}: " + ", ".join(f"{k} {v}" for k, v in summary[s]["by_route"].items())
                                       for s in STRATEGIES))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["dev", "blind", "hard-dev", "hard"], default="dev")
    ap.add_argument("--record", action="store_true", help="fetch missing answers from real Gemini")
    ap.add_argument("--max-live-calls", type=int, default=0)
    ap.add_argument("--pace", type=float, default=7.0, help="seconds between live calls (free tier)")
    ap.add_argument("--bug", choices=BUGS)
    ap.add_argument("--strategies", default=",".join(STRATEGIES))
    args = ap.parse_args()
    if args.record and not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("--record needs GEMINI_API_KEY")
    apply_bug(args.bug)

    cases = load_cases(args.set)
    provider = RecordedGemini(args.record, args.max_live_calls, args.pace)
    rows = {}
    for strategy in args.strategies.split(","):
        rows[strategy] = await run_strategy(strategy, cases, provider)
    if set(rows) != set(STRATEGIES):
        print(f"recorded; live calls this run: {provider.calls_this_run}, total so far: {provider.log.count}")
        return
    strong_cost = sum(r["cost_usd"] for r in rows["always-strong"])
    summary: dict = {s: summarise(rows[s], strong_cost) for s in STRATEGIES}
    print_table(args.set + (f" [seeded bug: {args.bug}]" if args.bug else ""), summary)
    gates = {name: bool(check(summary)) for name, check in GATES.items()}
    summary["gates"] = gates
    print("\ngates: " + ", ".join(f"{k} {'PASS' if v else 'FAIL'}" for k, v in gates.items()))
    print(f"\nlive Gemini calls this run: {provider.calls_this_run}; all runs: {provider.log.count} "
          f"({provider.log.data['busy_retries']} were 429 or 503 and retried)")

    RESULTS.mkdir(parents=True, exist_ok=True)
    name = f"bug-{args.bug}-{args.set}" if args.bug else args.set
    (RESULTS / f"{name}.json").write_text(json.dumps({"set": args.set, "bug": args.bug, "summary": summary,
                                                      "cases": rows}, indent=1, ensure_ascii=False))
    if not args.bug:
        path = RESULTS / "summary.json"
        combined = json.loads(path.read_text()) if path.exists() else {}
        combined[args.set] = summary
        combined["live_calls"] = provider.log.count
        combined["models"] = {"cheap": "gemini-3.5-flash-lite (reasoning_effort none)",
                              "strong": "gemini-3.5-flash-lite (reasoning_effort high)"}
        path.write_text(json.dumps(combined, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
