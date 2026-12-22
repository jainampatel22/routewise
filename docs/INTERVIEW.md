# Interview questions about routewise

Twelve questions an FDE interviewer would ask, with short answers grounded in the code. Numbers are in the README eval section.

**1. Why a gateway and not a change in the support tool?**
The support tool already speaks the OpenAI API. Pointing its base URL at routewise changes one setting, and every client (triage, replies, summaries, a future bot) gets routing, budgets, fallback and traces without code changes. The cost is one more hop and one more service to run.

**2. How does the router decide, and why not a model?**
`router.py` sums weighted signals from the YAML: keywords (fraud, RBI, prompt injection), Hindi script, length, question count, turns in a thread. It runs in microseconds, costs nothing and its reasons show up in every trace. A small classifier model would add a call and a cost to every request, and I would need labelled data I do not have. If the customer later has a few thousand labelled traces, a learned router can replace `decide` behind the same `Decision` type.

**3. What happens when the router is wrong?**
Two cases. Routed cheap but hard: the output checks catch some of it (schema, guardrails) and escalate. What they cannot catch is a valid but wrong answer, like a wrong category in valid JSON. That shows up as a silent failure in the eval, which is why the eval reports flagged and silent failures separately. Routed strong but easy: it costs more and nothing else. On the dev set, every pre-escalation was unnecessary, so I turned it off for the JSON routes.

**4. Why is the strong tier the same model with thinking on?**
On this free Gemini key, gemini-3.5-flash took 37 to 74 seconds a call and gemini-3.8-flash timed out at 60 seconds. flash-lite with `reasoning_effort: high` answered in 2 to 15 seconds. Thinking tokens are billed as output, so it is the expensive tier in practice, about 10 to 17 times the output tokens of the cheap tier on the dev set. gemini-3.5-flash and claude-haiku stay in the strong chain as fallbacks. At a paying customer I would test gemini-3.5-flash as the strong tier again.

**5. How do you know routing does not lose quality?**
Three strategies on the same prompts: always-cheap, always-strong, routewise. Pass means every deterministic check in the case passes. The blind set (48 prompts) was written and hash-frozen before any gateway code, and the harness refuses to run if it changed. Gates were fixed before the blind run: within 2 cases of always-strong, at most half its cost, and no more silent failures than always-cheap.

**6. Why record model answers instead of calling the model in CI?**
Cost, rate limits and repeatability. Every eval answer is a real Gemini answer recorded once (`evals/cache/`). `make eval` replays them, so CI runs offline and the same commit gives the same numbers. The catch: a prompt change needs a new recording (`make eval-live`), and the recordings go stale when Google updates the model.

**7. Walk me through a provider outage.**
The drill (`docs/POSTMORTEM-drill.md`): the primary is killed at request 20 of 90. The first request pays for 3 failed tries and falls back; the breaker opens; the next 32 requests skip the primary at once and go to the backup. 0 of 90 failed. It found a real bug: a hanging provider was retried on timeout, so one request waited 7.7 seconds (minutes with the live 60 s timeout). Timeouts now fall back immediately.

**8. Why can't checked routes stream tokens as they arrive?**
A check needs the whole answer. If I streamed the first tokens of a reply that later turned out to ask for an OTP, the customer would already have seen them. So checked routes buffer, check and then stream. Unchecked routes stream straight through, with fallback only before the first token.

**9. What would you change for a bank?**
Keys from a secret manager, not env vars. Previews off or encrypted at rest. Providers limited to ones with an India region and a data processing agreement. Audit export of traces to their SIEM. A human-review queue that consumes `needs_review` instead of leaving it to the client. Breaker and budget state in Postgres or Redis so several gateway replicas agree.

**10. How does this scale?**
The gateway is stateless apart from SQLite. One process handles a support team easily since time is spent waiting on providers. For many replicas: Postgres for traces, spend and idempotency (the queries are plain SQL), Redis for the cache and breaker state, and a queue for trace writes so a slow disk never slows a request.

**11. What are the weak spots today?**
The keyword router misses paraphrases. Budgets are counted after the call, so concurrent requests can overshoot a cap by a few calls. The breaker is per process. The baseline cost on the dashboard is an estimate for requests that never went strong. The eval checks are phrase lists; a correct answer worded oddly can fail.

**12. What does it cost to run, and what does it save?**
The gateway adds a few milliseconds and no model calls of its own. The saving depends on how many requests the cheap tier can take. The eval table gives the measured number for this workload, with the cost of escalations (a request that escalates pays for both tiers) included.
