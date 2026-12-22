# How routewise works

One request, from the support tool to SQLite, with the file and function for each step.

```
support tool --POST /v1/chat/completions--> app.py --> gateway.Gateway.handle
   auth (sha256 of the key) -> idempotency claim -> budget -> exact cache -> router.decide
   -> reliability.Caller.call_chain(tier) -> provider adapter -> checks.check_output
   -> (escalate: call_chain("strong") -> check again) -> cost -> trace row -> metrics -> response
```

## 1. The request arrives

`routewise/app.py`, `chat_completions`. It reads the JSON body and four headers: `Authorization` (the routewise key), `Idempotency-Key`, `x-routewise-route` and `x-routewise-tier`. A request with `"stream": true` goes to `Gateway.stream`, otherwise to `Gateway.handle`. Any `GatewayError` becomes an OpenAI-style error body with the right status (401, 400, 409, 429, 503).

## 2. Which route, which key

`gateway.py`:
- `resolve_route` takes the route from the header or from `model: "routewise/<route>"`. No route means `default`. An unknown route is a 400 listing the known ones.
- `Gateway.auth` hashes the key with SHA-256 and looks it up in `keys:` in the customer config. Keys are never stored in plain text.
- `parse_request` turns the body into a `ChatRequest` (`providers/base.py`).

## 3. Idempotency

`Gateway.handle` with an `Idempotency-Key`: `Store.idem_claim` (`store.py`) inserts a `pending` row for (key, idempotency key) before any model call. A second request with the same key and the same body gets the stored response back (`x-routewise-idempotent-replay: true`). Same key, different body: 409. Same key while the first is still running: 409. If the first call fails, `idem_release` deletes the row so the client can retry.

## 4. Budget

`Gateway._budget` reads today's spend for the key (`Store.spent_today`, the day is in the customer's timezone, Asia/Kolkata for Tijori Pay). At 100% of `daily_budget_usd` the request gets a 429 `budget_exceeded`. Past `soft_limit` (80%) the request still runs, but nothing is escalated to the strong tier.

## 5. Exact cache

`Gateway._run`: if the route allows caching and the request is not sampled (temperature 0 or unset), the cache key is a hash of route, pinned tier and the request fields. A hit returns the stored answer at cost 0. Only answers that passed every check are stored.

## 6. The router

`router.py`, `decide`. It reads the user text and scores the route's signals from the YAML (`keywords`, `long_input`, `question_count`, `devanagari`, `shouting`, `number_count`, `turn_count`). The score is the sum of the weights that fire.
- score >= threshold: strong tier, reason `predicted_hard`
- threshold - margin <= score < threshold: strong tier, reason `low_confidence`
- otherwise: cheap tier, reason `predicted_easy`

A route only uses a reason listed in its `escalate_on`. For Tijori Pay, `classify` and `extract` skip the first two and rely on the schema check (decided on the dev set). A pinned tier (`x-routewise-tier: cheap|strong`, used by the eval baselines) skips routing and escalation.

## 7. Calling a model with fallback

`reliability.py`, `Caller.call_chain(tier, req)` walks the tier's chain from the config (`tiers.cheap.live` or `.demo`):
- skip a model whose provider has no key (`skipped: no key`)
- skip a provider whose circuit breaker is open (`skipped: breaker open`)
- otherwise `call_model`: apply the model's `max_tokens_floor` and `reasoning_effort`, call the adapter under a timeout, retry 429 and 5xx with exponential backoff (or the `Retry-After` the provider asked for). A timeout is not retried on the same model: it moves to the next one. A 400 or an empty answer is not retried and does not count against the breaker.

Every step is written into `path`. `CircuitBreaker` (same file) is one per provider: 3 failures open it, after `cooldown_s` one probe is let through, success closes it.

Adapters are in `providers/`: `openai_compat.py` (OpenAI, and Gemini through its OpenAI-compatible endpoint), `anthropic.py` (Messages API), `mock.py` (demo mode: replays recorded Gemini answers from `evals/cache/` via `replay.py`, otherwise simple rules, plus fault injection for the drill).

## 8. Checking the answer

`checks.py`, `check_output`. For JSON routes it strips code fences, parses and validates against the route's JSON schema (`schema_failure`). Then the route's guardrails (`guardrail`): not empty, no request for an OTP, PIN, CVV or password (negations like "never share your OTP" are allowed), no full card (Luhn) or Aadhaar number, no internal terms from the config, a Hindi reply to a Hindi message, a word limit, every reference number from the thread kept in a summary.

## 9. Escalation

Back in `Gateway._run`: if the cheap answer failed a check whose kind is in `escalate_on`, the same request goes to the strong chain and is checked again. If the final answer still fails, it is returned with `status: needs_review` and the failures, never silently.

## 10. Cost, trace, metrics, response

- Cost: tokens times the model's price from the config (`ModelConfig.cost`). Thinking tokens are billed as output. The baseline ("what always-strong would have cost") is the strong attempt's real cost when there was one, otherwise an estimate (`Gateway._baseline`, multipliers measured on the dev set).
- `Store.add_spend` adds the cost to the key's day.
- `Gateway._trace` writes one row to the `traces` table (`stats.py` has the schema) with route, tier, model, decision, escalation, status, failures, tokens, cost, baseline, latency, cache hit, fallback and the attempts with their paths. The request and answer previews are masked by `stats.mask` (long numbers keep their last 4 digits). Errors are traced too.
- `Metrics.observe` (`metrics.py`) updates the Prometheus counters served at `/metrics`.
- The response is a normal OpenAI `chat.completion` with an extra `routewise` field and `x-routewise-*` headers.

## Streaming

`Gateway.stream`. Routes with checks cannot stream tokens as they arrive, because the check needs the whole answer: they run the full path above and then stream the checked answer as SSE chunks. Routes with no checks (`default`) stream straight from the provider and fall back only if the provider fails before the first token.

## Reading it back

- Dashboard: `web/` (Next.js). It calls `/api/stats`, `/api/traces`, `/api/traces/{id}`, `/api/evals`, proxied to the gateway by `web/next.config.ts`. Queries are in `routewise/stats.py`.
- MCP: `mcp/routewise_mcp.py` opens the same SQLite file read-only and exposes `stats_summary`, `list_traces`, `get_trace`.

## Evals and the drill

- `evals/run_eval.py` runs each case through a real `Gateway` three times (pinned cheap, pinned strong, routed). Its `RecordedGemini` provider answers from `evals/cache/`; with `--record` it fetches missing answers from Gemini (paced, capped, every call logged in `evals/results/live_calls.json`). Scoring is `evals/scoring.py`, written apart from `checks.py`.
- `drills/kill_primary.py` runs steady traffic, injects a fault into `mock-primary` mid-run and records breaker state per request.
