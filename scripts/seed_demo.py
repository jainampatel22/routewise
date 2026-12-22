"""Fill data/routewise.db with demo traffic so the dashboard has something real to show.

Sends the dev, blind and hard prompts through the gateway in demo mode (mocks replay the recorded Gemini
answers), repeats a few (exact cache hits), runs a small key past its budget (429s), and runs the
kill-primary drill on the same database (fallbacks). No network, no key.
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
os.environ["ROUTEWISE_MODE"] = "demo"

from run_eval import load_cases, request_body  # noqa: E402

from routewise.config import load_config  # noqa: E402
from routewise.gateway import Gateway, GatewayError  # noqa: E402

DB = Path(os.environ.get("ROUTEWISE_DB") or ROOT / "data" / "routewise.db")


async def main() -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(str(DB) + suffix).unlink(missing_ok=True)
    # The drill first, so the newest traces on the dashboard are the recorded Gemini answers.
    subprocess.run([sys.executable, str(ROOT / "drills" / "kill_primary.py"), "--db", str(DB)],
                   check=True, stdout=subprocess.DEVNULL)
    print(f"ran the kill-primary drill on {DB}")
    gw = Gateway(load_config(), db_path=DB)
    cases = load_cases("dev") + load_cases("blind") + load_cases("hard-dev") + load_cases("hard")
    served = refused = 0
    for case in cases + cases[:12]:  # the repeats are exact cache hits
        await gw.handle(request_body(case), "rw-demo-console")
        served += 1
    for case in cases[20:32]:  # the qa-bot key has a $0.002 daily budget; sampled, so no cache hits
        try:
            await gw.handle({**request_body(case), "temperature": 0.3}, "rw-demo-tiny")
        except GatewayError:
            refused += 1
    print(f"seeded {served} requests on support-console, {refused} budget refusals on qa-bot")


if __name__ == "__main__":
    asyncio.run(main())
