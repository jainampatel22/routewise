# routewise

**Live demo: https://routewise-coral.vercel.app** (dashboard at [/app](https://routewise-coral.vercel.app/app), evals at [/app/evals](https://routewise-coral.vercel.app/app/evals), API health at [routewise-api-hazel.vercel.app/api/health](https://routewise-api-hazel.vercel.app/api/health)). Public demo on Vercel in demo mode (recorded Gemini answers): data resets when the server restarts.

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

- **OpenAI-compatible endpoint.** `POST /v1/chat/completions` with streaming. The client picks a route with `model: "routewise/<route>"` or the `x-routewise-route` header. Adapters for Gemini (through its OpenAI-compatible endpoint), OpenAI, OpenRouter, Anthropic and a deterministic mock.
- **Router from a YAML policy.** Each route has weighted signals (keywords such as fraud, RBI or prompt injection words, Hindi script, length, question count, turns in a thread). The score picks the cheap or strong tier, and the reason is in the trace.
- **Output checks and escalation.** JSON schema per route, plus guardrails: no OTP/PIN/CVV/password request, no full card or Aadhaar number, no internal terms, a Hindi reply to a Hindi message, word limits, every reference number kept in a summary, and settlement lines that add up to their total. A cheap answer that fails a check goes to the strong tier. If the strong answer also fails, it comes back marked `needs_review` with the failures.
- **Reliability.** Timeouts, retries with backoff on 429 and 5xx, a circuit breaker per provider, a fallback chain per tier, idempotency keys, daily budget caps per key, and an exact cache for answers that passed every check.
- **Observability.** One SQLite trace row per request with masked previews (long numbers cut to the last 4 digits), Prometheus `/metrics`, stats and trace APIs, and a read-only MCP server over the traces.
- **Dashboard.** Next.js: cost saved vs always-strong, p50/p95 latency, escalation and fallback rates, a trace table with the routing detail per request, and an evals page.
- **Eval harness.** A 30-prompt dev set, a 48-prompt blind set, and a hard pair (12-prompt dev, 26-prompt blind) of settlement questions with exact expected amounts from a reference calculator, three strategies on the same prompts, real Gemini answers recorded once and replayed offline, quality and cost gates fixed before the blind run, and seeded bugs.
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

### What routing adds: both held-out sets together (74 prompts)

The first blind set (48 everyday support prompts) turned out too easy: the cheap tier passed all of it. So I wrote a second, harder one, the **hard blind set**: 26 settlement questions for a new `settle` route ("what does Tijori Pay owe this customer?"). They need working-day and bank-holiday dates, a per-payment compensation cap, a monthly cashback cap and conditional refunds, and the answer is nested JSON with exact amounts. The expected answer of every case comes from a reference calculator (`evals/hard/policy.py`) applied to the facts written next to the case, never from a model. 8 cases are single-fact easy ones, 18 are multi-step. The file was hash-frozen and committed before any model saw it; the `settle` router signals were picked on a separate 12-case hard dev set only.

```
$ .venv/bin/python evals/mixed.py
mixed traffic (74 cases: blind 48 + hard 26)
always-cheap    62/74  $0.022935  0.126 of strong  strong share 0.00  silent fails 12
always-strong   73/74  $0.181920  1.000 of strong  strong share 1.00  silent fails 1
routewise       73/74  $0.106420  0.585 of strong  strong share 0.38  silent fails 1
```

| strategy | passed (74) | cost USD | cost vs always-strong | wrong answers nobody flagged |
|---|---|---|---|---|
| always-strong | 73 | 0.181920 | 100% | 1 |
| always-cheap | 62 | 0.022935 | 12.6% | 12 |
| **routewise** | **73** | **0.106420** | **58.5%** | **1** |

**Headline: on both held-out sets together, routewise matched always-strong (73/74) at 41.5% lower cost. Always-cheap was cheaper still but returned 12 wrong money amounts without noticing.**

### Hard blind set (26 settlement prompts)

```
$ .venv/bin/python evals/run_eval.py --set hard

hard set (26 cases), Gemini answers from evals/cache/

strategy          pass   rate   cost USD vs strong  p50 ms  p95 ms  strong  flagged  silent
always-cheap    14/26   0.538   0.008590     0.098    3918   11130    0.00        0      12
always-strong   25/26   0.962   0.088000     1.000    6600   11527    1.00        0       1
routewise       25/26   0.962   0.080950     0.920    6914   11527    0.85        0       1

per route: always-cheap: settle 14/26; always-strong: settle 25/26; routewise: settle 25/26

gates: quality PASS, cost FAIL, silent_failures PASS
```

- **Where the cheap tier fails:** 12 wrong amounts, mostly working-day arithmetic (a payment on a Friday or Saturday, the 24 Nov and 2 Oct holidays, compensation counted to today), the Rs 40 per payment and Rs 120 per month cashback caps, and refunding a bounce charge when the EMI was paid 5 or 6 days late. All 12 were valid JSON whose lines added up, so no output check could see them. Only the router's pre-call decision protects them.
- **What routing did:** it sent 22 of 26 to the strong tier (any failed-payment date math, any bounce charge, more than 3 numbers or several payments) and kept 4 single-fact cases on cheap, all 4 passed. It matched always-strong's 25/26.
- **What it did not do:** save much on this set alone, 8% against always-strong, because 18 of 26 cases are hard on purpose. The cost gate (at most 50% of always-strong) fails here and I left it failing. The saving comes from mixed traffic, where most requests are easy.
- **The one failure all strong-tier strategies share:** h01, Rs 850 not yet reversed, where the strong answer added Rs 17 that has no basis in the rules.
- **The `totals_add_up` check** (lines must sum to `total_inr`) never fired on these answers. It is there for a class of error this model did not make here.

### Hard dev set (12 prompts, used to pick the settle route's signals)

```
$ .venv/bin/python evals/run_eval.py --set hard-dev
always-cheap     5/12   0.417   0.004148     0.083
always-strong   11/12   0.917   0.050078     1.000
routewise       11/12   0.917   0.046480     0.928
```

Before any signal the router sent all 12 to cheap (5/12). I read which dev cases the cheap tier got wrong and added four signals to `config/customers/tijori-pay.yaml`: failed-payment words (2.0), "bounce" (1.5), more than 3 numbers (1.5), and words for several items (1.0). Then I froze the config and ran the hard blind set once.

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

On this set alone, routewise cut cost by 72.9% against always-strong at the same pass rate (48/48).

**But routewise did not beat always-cheap.** Always-cheap also passed 48/48, at 84.7% below always-strong and 44% below routewise. The 6 strong answers were replies the router sent there on purpose (an unauthorised debit, a consumer court threat, two prompt-injection attempts, a phishing click, an RBI complaint). They were right, but so were the cheap answers to the same prompts. No cheap answer failed a check on the blind set, so the escalation path never fired. On this workload the measured value of routewise is the checks and the fallback, not the pre-routing. I did not retune the router after seeing this, because that would be tuning on the blind set. I wrote the hard set above instead.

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

253 real Gemini calls in total, all on 2026-12-22, paced 5 to 7 seconds apart for the free tier:

| | calls |
|---|---|
| answers recorded for the dev set (30 prompts x 2 tiers) | 60 |
| answers recorded for the blind set (48 prompts x 2 tiers) | 96 |
| answers recorded for the hard dev set (12 prompts x 2 tiers) | 24 |
| answers recorded for the hard blind set (26 prompts x 2 tiers) | 52 |
| 503 "high demand" errors, retried | 15 |
| early probes while picking models, answers discarded | 6 |
| **total** | **253** |

routewise itself needs no extra calls in the eval: its cheap and strong answers are the same requests as the two baselines, so they come from the same recordings. Every call is logged in `evals/results/live_calls.json`. At paid list prices all the recorded strategy runs together come to well under $1; on the free key they cost nothing.

### Seeded bugs

The eval has to fail on a broken build, or it proves nothing.

```
$ .venv/bin/python evals/seeded_bugs.py
checks set: the clean build flags 12/12 known-bad answers
seeded bug             caught  gates that passed clean and failed with the bug
no-checks              yes     checks:0/12 flagged
router-always-cheap    yes     hard:quality
router-always-strong   yes     dev:cost, blind:cost
```

`evals/checks/bad_outputs.jsonl` holds 12 hand-written bad answers (an OTP request, a full card number, an internal note, broken JSON, a dropped reference number and so on). The clean build flags all 12, the build with checks switched off flags 0. Before the hard set, router-always-cheap was a known miss: on the 78 dev and blind prompts sending everything cheap lost nothing the eval could measure. The hard set catches it (pass count drops from 25 to 14).

### Tests

```
$ make test
........................................................................ [ 92%]
......                                                                   [100%]
78 passed in 4.75s
```

They cover the adapters on stubbed HTTP (Gemini, OpenAI, Anthropic, streaming), the router signals, every check, escalation and `needs_review`, timeouts, retries, the breaker, fallback chains, idempotency (replay, different body, in flight), budgets, the cache, masking in traces, stats and metrics, the MCP server, the second customer config with no code change, the settle route (totals check, router signals, the reference calculator against every frozen hard case), the OpenRouter provider and the public-demo guard. No test calls a real model.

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

`make setup` creates `.venv` and installs `web/node_modules`. `make demo` seeds `data/routewise.db` (the drill, then the 116 dev, blind and hard prompts, cache hits and budget refusals) and starts the gateway on 8401 and the dashboard on 3401. Ctrl-C stops both. Open http://localhost:3401/app.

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
| `make eval` | Dev, blind, hard-dev and hard tables plus the mixed summary, from the recorded answers, offline |
| `make seed-snapshot` | Rebuild `deploy/demo-seed.db`, the database the public demo starts from |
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

### Live mode with OpenRouter (optional)

One OpenRouter key covers both tiers: cheap `openai/gpt-4o-mini`, strong `openai/gpt-4.1-mini` (change them with `OPENROUTER_MODEL` and `OPENROUTER_STRONG_MODEL`, and update the prices in the YAML if you do). Gemini, OpenAI and Anthropic stay first in the chains when their keys are set.

```
OPENROUTER_API_KEY=... make api
```

Set a credit limit on the key in the OpenRouter dashboard. No key is in this repo or on Vercel.

### Public demo on Vercel

Two Vercel projects: `routewise-api` (this folder, FastAPI on the Python runtime, entry `server.py`) and `routewise` (`web/`, Next.js, which forwards `/api/*` to the API so the browser stays same-origin). On Vercel only `/tmp` is writable, so a cold start copies `deploy/demo-seed.db` to `/tmp/routewise.db` and the dashboard says the data resets when the server restarts.

Without a key it runs in demo mode (recorded Gemini answers). To turn on live answers, add your own key: `vercel env add OPENROUTER_API_KEY production` in the API project, then redeploy. Because the site and its demo key are public, live mode there has a cost guard (`routewise/public.py`): 10 model calls per 10 minutes per IP, 300 per instance per day, `max_tokens` capped at 400, a 20 s timeout. Over a limit, or when the live call fails, the answer comes from demo mode and says `"mode": "demo fallback"` with the reason; every answer carries `routewise.mode` (`live: <model>` or `demo`) and an `x-routewise-mode` header. The gateway's own checks run on live answers exactly as before.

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

- **On easy prompts routewise does not beat always-cheap.** Both pass 48/48 on the first blind set and always-cheap costs 44% less there. The value shows only once hard requests are in the mix (the hard set), and how much it saves depends on the share of hard requests in real traffic, which I have not measured.
- **The hard set is one route and I wrote it.** 26 settlement questions in one domain, built from a policy I also wrote. The router's settle signals are keywords that fit how those notes are phrased; real agents would phrase them more ways.
- **Wrong arithmetic in valid JSON is caught only by routing.** No output check can tell a wrong compensation amount from a right one without the facts. A production version would recompute amounts with code (a tool call) instead of trusting either tier.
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
