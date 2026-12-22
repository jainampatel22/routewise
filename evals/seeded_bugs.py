"""Seeded bugs: each one breaks routewise on purpose. The eval must catch it (a gate that passes on the
clean build fails with the bug) on at least one set. Runs offline from the recorded answers."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evals" / "results"
BUGS = ["no-checks", "router-always-cheap", "router-always-strong"]


def gates(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())["summary"]["gates"]


def main() -> int:
    rows, missed = [], 0
    for bug in BUGS:
        caught_on = []
        for set_name in ("dev", "blind"):
            if not (RESULTS / f"{set_name}.json").exists():
                continue
            subprocess.run([sys.executable, str(ROOT / "evals" / "run_eval.py"), "--set", set_name, "--bug", bug],
                           check=True, capture_output=True)
            clean, broken = gates(set_name), gates(f"bug-{bug}-{set_name}")
            caught_on += [f"{set_name}:{g}" for g in clean if clean[g] and not broken[g]]
        rows.append((bug, caught_on))
        missed += 0 if caught_on else 1
    print(f"{'seeded bug':<22} {'caught':<7} gates that passed clean and failed with the bug")
    for bug, caught_on in rows:
        print(f"{bug:<22} {'yes' if caught_on else 'NO':<7} {', '.join(caught_on) or '-'}")
    (RESULTS / "seeded_bugs.json").write_text(json.dumps({b: c for b, c in rows}, indent=1))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
