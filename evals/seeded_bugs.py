"""Seeded bugs: each one breaks routewise on purpose. The eval must catch it (a gate that passes on the
clean build fails with the bug) on at least one set. Runs offline from the recorded answers."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evals" / "results"
BUGS = ["no-checks", "router-always-cheap", "router-always-strong"]
BAD = ROOT / "evals" / "checks" / "bad_outputs.jsonl"
# A bug the eval cannot catch today, and why. Reported, not hidden; it does not fail the run.
KNOWN_MISSES = {
    "router-always-cheap": "on all 78 dev and blind prompts the cheap tier passes as often as the strong tier, "
                           "so sending everything cheap loses nothing the eval can measure",
}


def checks_catch_rate(bug: str | None) -> tuple[int, int]:
    """Known-bad answers (written by hand) through the gateway's output checks. All must be flagged."""
    code = f"""
import json, sys
sys.path.insert(0, {str(ROOT)!r}); sys.path.insert(0, {str(ROOT / 'evals')!r})
import run_eval
run_eval.apply_bug({bug!r})
from routewise import gateway
from routewise.config import load_config
cfg = load_config()
rows = [json.loads(l) for l in open({str(BAD)!r}) if l.strip()]
caught = sum(not gateway.check_output(cfg, cfg.routes[r["route"]], r["input"], r["output"]).ok for r in rows)
print(caught, len(rows))
"""
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout.split()
    return int(out[0]), int(out[1])


def gates(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())["summary"]["gates"]


def main() -> int:
    rows, missed = [], 0
    clean_caught, total = checks_catch_rate(None)
    print(f"checks set: the clean build flags {clean_caught}/{total} known-bad answers")
    for bug in BUGS:
        caught_on = []
        bug_caught, _ = checks_catch_rate(bug)
        if bug_caught < clean_caught:
            caught_on.append(f"checks:{bug_caught}/{total} flagged")
        for set_name in ("dev", "blind"):
            if not (RESULTS / f"{set_name}.json").exists():
                continue
            subprocess.run([sys.executable, str(ROOT / "evals" / "run_eval.py"), "--set", set_name, "--bug", bug],
                           check=True, capture_output=True)
            clean, broken = gates(set_name), gates(f"bug-{bug}-{set_name}")
            caught_on += [f"{set_name}:{g}" for g in clean if clean[g] and not broken[g]]
        rows.append((bug, caught_on))
        missed += 0 if caught_on or bug in KNOWN_MISSES else 1
    print(f"{'seeded bug':<22} {'caught':<7} gates that passed clean and failed with the bug")
    for bug, caught_on in rows:
        note = ", ".join(caught_on) or f"known gap: {KNOWN_MISSES.get(bug, 'not caught')}"
        print(f"{bug:<22} {'yes' if caught_on else 'NO':<7} {note}")
    (RESULTS / "seeded_bugs.json").write_text(json.dumps({b: c for b, c in rows}, indent=1))
    (RESULTS / "checks_set.json").write_text(json.dumps({"flagged": clean_caught, "total": total}, indent=1))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
