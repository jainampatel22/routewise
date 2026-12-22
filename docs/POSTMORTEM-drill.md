# Postmortem: primary provider killed mid-traffic (drill, 2026-12-22)

Reference build for a fictional customer. This was a planned drill on my machine, not an incident.

## What I did

`drills/kill_primary.py` runs the real gateway in demo mode with steady traffic: the 78 dev and blind prompts, one request every 0.25 s, 90 requests in total. The primary provider (`mock-primary`, serving both tiers) is killed at request 20 and brought back at request 55. The breaker opens after 3 failures and its cooldown is cut to 5 s so the drill takes about 30 s. I ran it with the primary refusing connections (`--fault down`) and with it hanging until the timeout (`--fault slow`, 2 s timeout), the hang case before and after the fix below. Traffic replays the recorded Gemini answers. The before-fix run used sampled requests with rule-based mock answers; fault handling does not depend on the answer text.

## What happened (numbers from `docs/drill/timeline-*.json`)

| | refuses (down) | hangs, before fix | hangs, after fix |
|---|---|---|---|
| requests failed | 0 of 90 | 0 of 90 | 0 of 90 |
| served by the backup while the primary was dead | 35 of 35 | 35 of 35 | 35 of 35 |
| requests that skipped the dead primary at once (breaker open) | 32 | 32 | 30 |
| requests that paid for a failed call first | 3 | 3 | 5 |
| worst latency while dead | 1,528 ms | **7,745 ms** | **2,152 ms** |
| median latency while dead | 97 ms | 93 ms | 97 ms |
| restore to first request on the primary again | 3.4 s | 3.5 s | 4.1 s |

Timeline of the refuse case (abridged from the drill output):

```
 n    t_s primary   breaker          served_by     ms  path
 19   5.75      up    closed         mock-cheap     48  mock-cheap: ok
 20   7.53    down      open mock-strong-backup   1528  mock-strong: failed: unreachable > mock-strong-backup: ok
 21   7.87    down      open  mock-cheap-backup     96  mock-cheap: skipped: breaker open > mock-cheap-backup: ok
 35  12.82    down      open  mock-cheap-backup     97  mock-cheap: failed: unreachable > mock-cheap-backup: ok   (half-open probe)
 55  19.78      up      open mock-strong-backup     93  mock-strong: skipped: breaker open > mock-strong-backup: ok
 65  23.19      up    closed         mock-cheap     44  mock-cheap: ok
breaker: open at 7.43s, half_open 12.73s, open 12.73s, half_open 17.95s, open 17.95s, half_open 23.14s, closed 23.19s
```

## What went well

- No customer-facing failure. Every request during the outage was answered by the backup, with the fallback path in the trace and in the `routewise` field of the response.
- The breaker did its job: after the first request, 30 to 32 requests skipped the dead provider without waiting on it.
- One breaker per provider meant the cheap and strong models on the same dead provider were both skipped after one set of failures.

## What went wrong

1. **A hanging provider cost one request 7.7 s.** The first request after the kill tried the primary three times (the first call and 2 retries), each waiting for the full timeout, with backoff in between. With the live timeout of 60 s that request would wait about 3 minutes. Retrying a timeout on the same provider is the wrong move: the caller has already paid the full wait once.
2. **Recovery lags by up to one cooldown.** The primary came back at request 55, but traffic only returned at request 65 (3.4 s later), because the breaker waits for its cooldown before probing. With the real 30 s cooldown, a recovered provider stays unused for up to 30 s. That is fine here because the backup is healthy and priced the same. It would matter if the backup were more expensive.
3. **Each half-open probe is a real customer request.** The probes at 12.7 s and 18.0 s failed, and the requests that carried them paid the failed call before falling back. For a refused connection that is milliseconds. For a hang it is one full timeout per cooldown.

## Fixes

- **Done:** a timeout now moves straight to the next model in the chain instead of retrying the same one (`routewise/reliability.py`, `Caller.call_model`). 429s and 5xx still retry with backoff, because those usually clear in seconds. Worst latency in the hang drill went from 7,745 ms to 2,152 ms. Tested in `tests/test_reliability.py::test_timeout_is_enforced`.
- **Not done, next:** probe a half-open provider with a synthetic health request instead of a customer's request, so no customer pays for a probe.
- **Not done, next:** keep breaker state in a shared store (SQLite or Redis) when running more than one gateway process. Today each process learns about an outage on its own.

## How to repeat it

```
make drill            # both faults, writes docs/drill/timeline-down.json and timeline-slow.json
```
