PY ?= python3
VENV := .venv
VPY := $(CURDIR)/$(VENV)/bin/python
API_PORT ?= 8401
WEB_PORT ?= 3401

.PHONY: setup api web seed seed-snapshot demo eval eval-live eval-bugs drill test mcp screenshots check-config clean

$(VPY):
	$(PY) -m venv $(VENV)
	$(VPY) -m pip install -q --upgrade pip
	$(VPY) -m pip install -q -r requirements-dev.txt

web/node_modules:
	cd web && npm install --no-audit --no-fund

setup: $(VPY) web/node_modules

api: $(VPY)
	$(VPY) -m uvicorn routewise.app:app --host 127.0.0.1 --port $(API_PORT)

web: web/node_modules
	cd web && API_URL=http://127.0.0.1:$(API_PORT) npx next dev -p $(WEB_PORT)

# Demo traffic: dev and blind prompts with recorded answers, cache hits, budget refusals, the drill.
seed: $(VPY)
	ROUTEWISE_MODE=demo $(VPY) scripts/seed_demo.py

# The seeded database the public demo copies to /tmp on a cold start (seeding live takes ~40 s).
seed-snapshot: $(VPY)
	rm -f deploy/demo-seed.db*
	ROUTEWISE_DB=$(CURDIR)/deploy/demo-seed.db ROUTEWISE_MODE=demo $(VPY) scripts/seed_demo.py
	$(VPY) -c "import sqlite3; c = sqlite3.connect('deploy/demo-seed.db'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.execute('PRAGMA journal_mode=DELETE'); c.execute('VACUUM'); c.close()"
	rm -f deploy/demo-seed.db-wal deploy/demo-seed.db-shm

demo: setup seed
	API_PORT=$(API_PORT) WEB_PORT=$(WEB_PORT) ./scripts/demo.sh

# Offline: every model answer comes from evals/cache (recorded real Gemini answers).
eval: $(VPY)
	$(VPY) evals/run_eval.py --set dev
	$(VPY) evals/run_eval.py --set blind
	$(VPY) evals/run_eval.py --set hard-dev
	$(VPY) evals/run_eval.py --set hard
	$(VPY) evals/mixed.py
	@node web/scripts/eval-snapshot.mjs

# Fetch answers missing from evals/cache from real Gemini (needs GEMINI_API_KEY), paced for the free tier.
eval-live: $(VPY)
	$(VPY) evals/run_eval.py --set dev --record --max-live-calls 80
	$(VPY) evals/run_eval.py --set blind --record --max-live-calls 110
	$(VPY) evals/run_eval.py --set hard-dev --record --max-live-calls 40
	$(VPY) evals/run_eval.py --set hard --record --max-live-calls 70

eval-bugs: $(VPY)
	$(VPY) evals/seeded_bugs.py
	@node web/scripts/eval-snapshot.mjs

drill: $(VPY)
	$(VPY) drills/kill_primary.py --fault down
	$(VPY) drills/kill_primary.py --fault slow
	@node web/scripts/eval-snapshot.mjs

test: $(VPY)
	$(VPY) -m pytest -q

check-config: $(VPY)
	$(VPY) -c "from routewise.config import load_config; c = load_config(); print('ok:', c.customer, '| routes:', ', '.join(c.routes), '| mode:', c.resolved_mode())"

# Read-only MCP server over stdio (stats_summary, list_traces, get_trace).
mcp: $(VPY)
	$(VPY) mcp/routewise_mcp.py

screenshots: web/node_modules
	cd web && WEB_URL=http://localhost:$(WEB_PORT) node scripts/screenshots.mjs

clean:
	rm -rf data web/.next
