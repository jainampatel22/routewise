# Runbook: routewise at a customer

Reference build for a fictional customer. Commands assume the repo root.

## Start and stop

| What | Command | Port |
|---|---|---|
| Gateway | `make api` | 8401 |
| Dashboard | `make web` | 3401 |
| Both, with demo data | `make demo` (Ctrl-C stops both) | 8401, 3401 |
| Docker | `docker compose up --build` / `docker compose down` | 8401, 3401 |

Health: `curl localhost:8401/api/health` returns the mode (live or demo) and the state of every breaker.

## Config changes

1. Edit `config/customers/<customer>.yaml` (or point `ROUTEWISE_CONFIG` at a new file).
2. `make check-config`. A bad file fails at startup with the reason (unknown model in a chain, a tier with no demo model, a missing `default` route, an unknown signal type).
3. `make eval`. If a router or check change moves a gate (quality, cost, silent failures), do not ship it.
4. Restart the gateway. Config is read once at startup.

## Alerts and what to do

Metrics are at `/metrics` (Prometheus text format).

| Signal | Likely cause | First step |
|---|---|---|
| `routewise_breaker_state{provider=...} == 1` for more than 5 minutes | Provider down or rate limiting us | `curl /api/health`. Check `routewise_errors_total` and recent traces with `only=fallback`. Traffic is on the next model in the chain; check its cost. |
| `routewise_errors_total{code="all_providers_failed"}` rising | Every model in a tier is failing | Check keys (`skipped: no key` in a trace), then provider status pages. Add a model to the chain in the YAML if one provider is out for long. |
| `routewise_errors_total{code="budget_exceeded"}` | A key hit its daily cap | Look at the key's traces. A loop in the client is more likely than real demand. Raise `daily_budget_usd` only after that. |
| `routewise_escalations_total` rate doubles | Prompt or traffic change, or the cheap model got worse | `list_traces only=escalated` and read the failures. Re-run `make eval`. |
| `needs_review` count rising | Both tiers failing a check | Read the failures in the trace. If it is one check on one route, the client prompt likely changed. |

## Rolling back

- Config: the YAML is in git. `git revert` the change and restart.
- Code: deploy the previous image tag. The SQLite schema only adds tables with `CREATE TABLE IF NOT EXISTS`, so an older build reads a newer database.
- Data: `data/routewise.db` holds traces, spend, cache and idempotency keys. Back it up with `sqlite3 data/routewise.db ".backup backup.db"` while running. Deleting the cache table is always safe.

## Data residency

The gateway stores masked previews (long numbers cut to the last 4 digits) and full model answers in SQLite, on the customer's own disk. Nothing leaves except the calls to the model providers configured in the YAML. For a customer that needs India-only processing, configure only providers and regions that meet that, and remove the others from the chains.

## Changing a prompt or a model

The eval replays recorded answers from `evals/cache/`, keyed by the exact request. A changed client prompt, model or `reasoning_effort` has no recording yet.

1. Load the provider key into the shell only (`set -a; . ./.env; set +a`). Never commit it; `.env*` is gitignored except `.env.example`.
2. `make eval-live`. It calls the model only for missing answers, about 7 s apart, and stops at `--max-live-calls`. Every call is appended to `evals/results/live_calls.json`.
3. `make eval` and `make eval-bugs`. Compare with the previous `evals/results/summary.json` in git. Ship only if the gates still pass.
4. Commit the new cache files with the change, so CI and other machines replay the same answers.

Never re-record or tune against `evals/blind/`. If the blind numbers move, report them; do not change the router to fix them.

## Failure drill

`make drill` kills the primary provider mid-traffic and writes `docs/drill/timeline-*.json`. See `docs/POSTMORTEM-drill.md`.
