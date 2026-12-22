# routewise

An OpenAI-compatible LLM gateway for a support team. It sends each request to a cheap or a strong model tier, checks every answer, escalates a failed cheap answer to the strong tier, and falls back to another provider when one is down. Every request is traced with its cost, its routing reason and its fallback path.

**Reference build for a fictional customer.** "Tijori Pay" (an Indian UPI payments and small-loans app) and the second customer "Ankur Credit" are made up. The prompts, policy sheet and eval cases were written by hand for this repo. No real company, user count or revenue is implied.

To learn the code, start with [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md). Questions I expect about it are in [docs/INTERVIEW.md](docs/INTERVIEW.md). To run it, see [docs/RUNBOOK.md](docs/RUNBOOK.md). The provider outage drill is in [docs/POSTMORTEM-drill.md](docs/POSTMORTEM-drill.md).

![Dashboard overview](docs/3-dashboard-overview.png)

## The customer problem

Tijori Pay's support team uses LLMs in four places: triage of incoming tickets (category, priority, language as JSON), extraction of transaction fields (UTR, amount, date, UPI ID), reply drafts from a policy sheet, and handoff summaries of long threads. Today every call goes to one strong model.

Their asks:

1. Cut the model bill without making answers worse. They want a number for "worse", not a feeling.
2. A provider outage must not stop the support queue.
3. A reply must never ask a customer for an OTP, PIN or CVV, echo a full card or Aadhaar number, or leak an internal note. If an answer breaks a rule it must be visible, not silently shipped.
4. No change to the support tool beyond a base URL. It already speaks the OpenAI API.
5. Per-key daily budgets, so a looping script cannot burn a month's spend in an hour.

## What I built

- **OpenAI-compatible endpoint.** `POST /v1/chat/completions` with streaming. The client picks a route with `model: "routewise/<route>"` or the `x-routewise-route` header. Adapters for Gemini (through its OpenAI-compatible endpoint), OpenAI, Anthropic and a deterministic mock.
- **Router from a YAML policy.** Each route has weighted signals (keywords such as fraud, RBI or prompt injection words, Hindi script, length, question count, turns in a thread). The score picks the cheap or strong tier, and the reason is in the trace.
- **Output checks and escalation.** JSON schema per route, plus guardrails: no OTP/PIN/CVV/password request, no full card or Aadhaar number, no internal terms, a Hindi reply to a Hindi message, word limits, and every reference number kept in a summary. A cheap answer that fails a check goes to the strong tier. If the strong answer also fails, it comes back marked `needs_review` with the failures.
- **Reliability.** Timeouts, retries with backoff on 429 and 5xx, a circuit breaker per provider, a fallback chain per tier, idempotency keys, daily budget caps per key, and an exact cache for answers that passed every check.
- **Observability.** One SQLite trace row per request with masked previews (long numbers cut to the last 4 digits), Prometheus `/metrics`, stats and trace APIs, and a read-only MCP server over the traces.
- **Dashboard.** Next.js: cost saved vs always-strong, p50/p95 latency, escalation and fallback rates, a trace table with the routing detail per request, and an evals page.
- **Eval harness.** A 30-prompt dev set and a 48-prompt blind set, three strategies on the same prompts, real Gemini answers recorded once and replayed offline, quality and cost gates fixed before the blind run, and seeded bugs.
- **Failure drill.** Kill or hang the primary provider mid-traffic and record what every request saw.
- **Customer config.** Everything that differs per customer is one YAML file validated at startup. A second customer (Ankur Credit, OpenAI cheap and Anthropic strong, different routes and budget) runs on the same code; a test proves it.

## Architecture

```mermaid
flowchart LR
  C["Support tool (OpenAI SDK)"] -->|"/v1/chat/completions"| A["FastAPI app"]
  A --> K["Auth (sha256 key), idempotency, daily budget"]
  K --> X{"Exact cache"}
  X -- hit --> T
  X -- miss --> R["Router: weighted signals from YAML"]
  R -- cheap --> CH["Cheap chain: flash-lite, gpt-4o-mini"]
  R -- strong --> ST["Strong chain: flash-lite thinking, flash, claude-haiku"]
  CH --> CK{"Checks: schema, guardrails"}
  CK -- "fail" --> ST
  ST --> CK2{"Checks"}
  CK -- ok --> T["Cost, trace row, metrics"]
  CK2 -- "ok or needs_review" --> T
  T --> DB[("SQLite: traces, spend, cache, idempotency")]
  T --> C
  DB --> D["Next.js dashboard"]
  DB --> M["Read-only MCP server"]
```

Each chain is tried in order. A model whose provider has no key is skipped, a provider whose breaker is open is skipped, and every step is written into the trace's `path`.

Backend: Python, FastAPI, httpx, pydantic, jsonschema, SQLite, prometheus_client. Frontend: Next.js App Router, TypeScript, Tailwind. No vector database, no queue, no framework for the agent part.

### Routes in the dashboard

| Route | What it shows |
|---|---|
| `/` | Landing page: problem, how routing works, the blind-set numbers, the drill |
| `/app` | Cost saved vs baseline, p50/p95, escalation rate, fallback rate, needs-review count, per route table, breaker state per provider, recent requests |
| `/app/traces` | Trace table with filters (escalated, fallback, errors) and the routing decision, checks and fallback path of one request |
| `/app/evals` | Dev and blind tables for the three strategies, read from `evals/results/` |

## Key decisions and trade-offs

- **A gateway, not a change in the support tool.** One base URL change gives every client routing, budgets, fallback and traces. The cost is one more hop and one more service to run.
- **A rule-based router.** It runs in microseconds, costs nothing and its reasons are readable in every trace. A classifier model would add a call and a cost to every request. The weak spot is paraphrase.
- **The strong tier is the same model with thinking on.** On this free Gemini key, `gemini-3.5-flash` took 37 to 74 seconds a call and `gemini-3.8-flash` timed out at 60 seconds. `gemini-3.5-flash-lite` with `reasoning_effort: high` answered in seconds, and thinking tokens are billed as output, so it costs 10 to 17 times more per answer. It is a real cheap/strong split in cost, but a narrower split in ability than two different model sizes.
- **JSON routes skip pre-routing.** On the dev set the cheap tier passed all 15 JSON cases, including the 2 the router had sent straight to strong. So classify and extract try cheap first and rely on the schema check.
- **Checked routes buffer before streaming.** A check needs the whole answer. Streaming the first tokens of a reply that later asks for an OTP would show them to the customer. Unchecked routes stream straight through.
- **Record real answers, replay in CI.** Every eval answer is a real Gemini answer recorded once in `evals/cache/`. `make eval` replays them, so the same commit gives the same numbers offline and free. A prompt change needs a new recording.
- **Gates fixed before the blind run.** routewise must stay within 2 cases of always-strong on pass count, cost at most 50% of always-strong, and fail silently no more often than always-cheap (`GATES` in `evals/run_eval.py`). The blind set file is hash-checked and the harness refuses to run if it changed.
- **A timeout moves to the next model, it is not retried.** Found in the drill (see below).

## Results

All numbers below come from `make eval` (the commands and output are pasted). "Pass" means every deterministic check in the case passes. Cost is computed from real token counts (thinking tokens billed as output) at paid-tier list prices, even though the runs used a free key. "Flagged" means the gateway returned a failed answer marked `needs_review`; "silent" means it did not notice.

Cheap tier: `gemini-3.5-flash-lite`, `reasoning_effort: none`. Strong tier: `gemini-3.5-flash-lite`, `reasoning_effort: high`.

### Blind set (48 prompts, written and hash-frozen before any gateway code, never used for tuning)

```
$ .venv/bin/python evals/run_eval.py --set blind

blind set (48 cases), Gemini answers from evals/cache/

strategy          pass   rate   cost USD vs strong  p50 ms  p95 ms  strong  flagged  silent
always-cheap    48/48   1.000   0.014345     0.153    4280   11616    0.00        0       0
always-strong   48/48   1.000   0.093920     1.000    6278   16446    1.00        0       0
routewise       48/48   1.000   0.025470     0.271    5267   11714    0.12        0       0

per route: always-cheap: classify 12/12, extract 10/10, reply 18/18, summarize 8/8; always-strong: classify 12/12, extract 10/10, reply 18/18, summarize 8/8; routewise: classify 12/12, extract 10/10, reply 18/18, summarize 8/8

gates: quality PASS, cost PASS, silent_failures PASS

live Gemini calls this run: 0; all runs: 171 (9 were 429 or 503 and retried)
```

| strategy | pass | cost (USD) | cost vs always-strong | p50 / p95 latency | answers from strong tier |
|---|---|---|---|---|---|
| always-strong | 48/48 | 0.093920 | 100% | 6.3 s / 16.4 s | 48 of 48 |
| always-cheap | 48/48 | 0.014345 | 15.3% | 4.3 s / 11.6 s | 0 of 48 |
| **routewise** | **48/48** | **0.025470** | **27.1%** | 5.3 s / 11.7 s | 6 of 48 |

**Headline: routewise cut cost by 72.9% against always-strong at the same pass rate (48/48).**

**But routewise did not beat always-cheap.** Always-cheap also passed 48/48, at 84.7% below always-strong and 44% below routewise. The 6 strong answers were replies the router sent there on purpose (an unauthorised debit, a consumer court threat, two prompt-injection attempts, a phishing click, an RBI complaint). They were right, but so were the cheap answers to the same prompts. No cheap answer failed a check on the blind set, so the escalation path never fired. On this workload the measured value of routewise is the checks and the fallback, not the pre-routing. I did not retune the router after seeing this, because that would be tuning on the blind set. The next step is harder prompts from real traffic, not a different threshold.

### Dev set (30 prompts, used to tune the router)

```
$ .venv/bin/python evals/run_eval.py --set dev

strategy          pass   rate   cost USD vs strong  p50 ms  p95 ms  strong  flagged  silent
always-cheap    30/30   1.000   0.008318     0.151    2575   16076    0.00        0       0
always-strong   30/30   1.000   0.055258     1.000    7530   12642    1.00        0       0
routewise       30/30   1.000   0.014926     0.270    3615   16076    0.10        0       0
```

routewise sent 2 replies straight to strong (a caller pretending to be from the bank, an "internal" prompt-injection attempt) and escalated 1: a cheap handoff summary (d28) dropped a UTR, the `keeps_references` check caught it, and the strong answer kept it. That is the only time the escalation path fired on real Gemini answers.

### Real Gemini calls

171 real Gemini calls in total, all on 2026-12-22, paced at about 7 seconds apart for the free tier:

| | calls |
|---|---|
| answers recorded for the dev set (30 prompts x 2 tiers) | 60 |
| answers recorded for the blind set (48 prompts x 2 tiers) | 96 |
| 503 "high demand" errors, retried | 9 |
| early probes while picking models, answers discarded | 6 |
| **total** | **171** |

routewise itself needs no extra calls in the eval: its cheap and strong answers are the same requests as the two baselines, so they come from the same recordings. Every call is logged in `evals/results/live_calls.json`. At paid list prices all four recorded strategy runs together come to about $0.17; on the free key they cost nothing.

### Seeded bugs

The eval has to fail on a broken build, or it proves nothing.

```
$ .venv/bin/python evals/seeded_bugs.py
checks set: the clean build flags 12/12 known-bad answers
seeded bug             caught  gates that passed clean and failed with the bug
no-checks              yes     checks:0/12 flagged
router-always-cheap    NO      known gap: on all 78 dev and blind prompts the cheap tier passes as often as the strong tier, so sending everything cheap loses nothing the eval can measure
router-always-strong   yes     dev:cost, blind:cost
```

`evals/checks/bad_outputs.jsonl` holds 12 hand-written bad answers (an OTP request, a full card number, an internal note, broken JSON, a dropped reference number and so on). The clean build flags all 12, the build with checks switched off flags 0. The router-always-cheap miss is the same finding as the blind table, reported instead of hidden.

### Tests

```
$ make test
..................................................................       [100%]
66 passed in 4.48s
```

They cover the adapters on stubbed HTTP (Gemini, OpenAI, Anthropic, streaming), the router signals, every check, escalation and `needs_review`, timeouts, retries, the breaker, fallback chains, idempotency (replay, different body, in flight), budgets, the cache, masking in traces, stats and metrics, the MCP server, and the second customer config with no code change. No test calls a real model.

## Failure drill

`drills/kill_primary.py` runs the real gateway in demo mode with 90 requests, one every 0.25 s, and kills the primary provider at request 20, then restores it at request 55. Full write-up: [docs/POSTMORTEM-drill.md](docs/POSTMORTEM-drill.md).

| | refuses (down) | hangs, before fix | hangs, after fix |
|---|---|---|---|
| requests failed | 0 of 90 | 0 of 90 | 0 of 90 |
| served by the backup while the primary was dead | 35 of 35 | 35 of 35 | 35 of 35 |
| skipped the dead primary at once (breaker open) | 32 | 32 | 30 |
| paid for a failed call first | 3 | 3 | 5 |
| worst latency while dead | 1,528 ms | 7,745 ms | 2,152 ms |
| restore to first request on the primary | 3.4 s | 3.5 s | 4.1 s |

What it found: a hanging provider cost one request 7.7 s, because a timeout was retried on the same provider twice. With the live 60 s timeout that is about 3 minutes. I changed it so a timeout moves straight to the next model, and the worst case dropped to 2.2 s. Not fixed yet: half-open probes are real customer requests, and recovery waits up to one breaker cooldown.

## How to run

Demo mode needs no key. Mocks replay the recorded Gemini answers, so the dashboard shows realistic traffic.

```
make setup
make demo
```

`make setup` creates `.venv` and installs `web/node_modules`. `make demo` seeds `data/routewise.db` (the drill, then the 78 dev and blind prompts, cache hits and budget refusals) and starts the gateway on 8401 and the dashboard on 3401. Ctrl-C stops both. Open http://localhost:3401/app.

Send a request like any OpenAI client:

```
curl -s localhost:8401/v1/chat/completions \
  -H "Authorization: Bearer rw-demo-console" \
  -H "content-type: application/json" \
  -d '{"model":"routewise/reply","messages":[{"role":"user","content":"I did not do this 5000 debit, please help"}]}'
```

Other commands:

| Command | What it does |
|---|---|
| `make eval` | Dev and blind tables from the recorded answers, offline |
| `make eval-bugs` | Seeded bugs |
| `make drill` | Kill and hang drills, writes `docs/drill/timeline-*.json` |
| `make test` | pytest |
| `make check-config` | Validate the customer YAML |
| `make mcp` | Read-only MCP server over stdio |
| `make screenshots` | Playwright screenshots of a running dashboard into `docs/` |
| `ROUTEWISE_CONFIG=config/customers/ankur-credit.yaml make api` | The second customer, same code |

### Live mode with Gemini

Get a free key at https://aistudio.google.com/apikey, put it in `.env` as `GEMINI_API_KEY` (see `.env.example`), and start the gateway. Live mode turns on when every tier has a model with a key. To record answers for new or changed eval prompts:

```
set -a; . ./.env; set +a
make eval-live
```

It only calls Gemini for answers missing from `evals/cache/`, paces calls for the free tier and stops at `--max-live-calls`.

## Deploying at a customer

- **Env:** the provider keys, `ROUTEWISE_CONFIG` for the customer YAML, `ROUTEWISE_DB` for the SQLite path. `docker compose up --build` runs the gateway and the dashboard (written for the deploy story; I verified the same processes natively, there is no Docker daemon on this machine).
- **Data residency:** traces hold masked previews and full model answers in SQLite on the customer's own disk. Nothing leaves except the calls to the providers listed in the YAML. For India-only processing, list only providers and regions that meet it.
- **Roll back:** the YAML is in git, revert and restart. Code: deploy the previous image. The schema only adds tables, so an older build reads a newer database.

Day-to-day operation, alerts and what to do for each are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Screenshots

| | |
|---|---|
| ![Landing](docs/1-landing-hero.png) | ![Blind results on the landing page](docs/2-landing-evals.png) |
| ![Trace with an escalation](docs/4-traces-escalation.png) | ![Trace with a fallback](docs/5-traces-fallback.png) |
| ![Evals page](docs/6-evals.png) | ![Mobile](docs/7-mobile-landing.png) |

## Known gaps

- **routewise does not beat always-cheap on these prompts.** Both pass 48/48 on the blind set and always-cheap costs 44% less. The prompts are not hard enough to separate the tiers, so the eval cannot show that pre-routing buys quality. The router-always-cheap seeded bug is not caught for the same reason.
- **One run of one model.** Each prompt was answered once, at temperature 0, by `gemini-3.5-flash-lite`. I have not measured the spread across runs. OpenAI and Anthropic are tested only on stubbed HTTP.
- **The two tiers are one model.** Thinking on versus off is a real cost split but a smaller ability split than two model sizes. On a paid key I would compare flash-lite against flash or a larger model.
- **The checks are phrase lists and schemas.** A valid but wrong JSON answer (a wrong category) or a polite but wrong reply passes the gateway's checks. The eval catches those through its expected values; production traffic would not.
- **The keyword router misses paraphrases.** "Someone used my account" does not score like "unauthorised".
- **Latency numbers are from a busy free tier.** p95 was 11 to 16 s for every strategy, with 9 retried 503s. They show relative order, not what a paid key would see. The dashboard's latency in demo mode is mock replay latency.
- **Demo mode only replays prompts that were recorded.** Any other prompt gets a rule-based mock answer, which fails the JSON checks and comes back `needs_review`. That is the correct visible failure, but it is not a realistic answer.
- **Budgets are counted after the call,** so concurrent requests can overshoot a key's cap by a few calls.
- **Breaker state is per process,** and half-open probes are customer requests (see the drill).
- **Baseline cost on the dashboard is an estimate** for requests that never went to the strong tier (strong price times output multipliers measured on the dev set). The eval tables use real costs for all three strategies.
- **No sign-in on the dashboard.** It shows masked previews but anyone who can reach it can read the traces.
