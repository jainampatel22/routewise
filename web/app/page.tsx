import Link from "next/link";
import { ArrowRight, Braces, CircuitBoard, Coins, FileSearch, GitFork, Gauge, KeyRound, Repeat, ShieldCheck, Split, Timer, Wallet } from "lucide-react";
import { Wordmark } from "@/components/Wordmark";
import { EvalTable, type SetSummary } from "@/components/EvalTable";
import { Architecture } from "@/components/landing/Architecture";
import { FadeUp } from "@/components/landing/FadeUp";
import { RunTabs } from "@/components/landing/RunTabs";
import snapshot from "@/lib/eval-snapshot.json";

type Snap = {
  evals: { dev?: SetSummary; blind?: SetSummary; hard?: SetSummary; mixed?: SetSummary; live_calls?: number } | null;
  seededBugs: Record<string, string[]> | null;
  drill: Record<string, number | null> | null;
};
const snap = snapshot as unknown as Snap;
const blind = snap.evals?.blind;
const dev = snap.evals?.dev;
const hard = snap.evals?.hard;
const mixed = snap.evals?.mixed;

const STACK = ["Python", "FastAPI", "httpx", "pydantic", "SQLite", "Prometheus", "MCP", "Gemini API", "OpenAI API format", "Anthropic API", "Next.js", "TypeScript", "Tailwind", "Playwright", "pytest"];

function Section({ id, eyebrow, title, children }: { id?: string; eyebrow: string; title: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <FadeUp>
        <div className="eyebrow">{eyebrow}</div>
        <h2 className="mt-3 max-w-3xl text-[32px] font-medium leading-tight tracking-[-0.03em] sm:text-[40px]">{title}</h2>
        <div className="mt-10">{children}</div>
      </FadeUp>
    </section>
  );
}

function BigNum({ value, label }: { value: string; label: string }) {
  return (
    <div className="card p-6">
      <div className="num text-[40px] font-medium tracking-[-0.03em] text-ink">{value}</div>
      <div className="mt-1 text-[13px] text-muted">{label}</div>
    </div>
  );
}

export default function Landing() {
  return (
    <div className="overflow-x-hidden">
      <div className="border-b border-line bg-white px-4 py-2 text-center text-[13px] text-body">
        Reference build for a fictional customer · runs offline in demo mode · <a href="#evals" className="text-ink underline underline-offset-2">See the evals</a>
      </div>

      <header className="sticky top-0 z-30 border-b border-line/60 bg-canvas/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4 sm:px-8">
          <Wordmark />
          <nav className="hidden gap-7 text-[14px] text-body md:flex">
            <a href="#how" className="hover:text-ink">How it works</a>
            <a href="#guardrails" className="hover:text-ink">Guardrails</a>
            <a href="#evals" className="hover:text-ink">Evals</a>
            <a href="#run" className="hover:text-ink">Run it</a>
          </nav>
          <div className="flex gap-2">
            <a href="https://github.com/jainampatel22" className="btn-secondary btn-sm hidden sm:inline-flex">GitHub</a>
            <Link href="/app" className="btn-primary btn-sm">Open dashboard</Link>
          </div>
        </div>
      </header>

      <section className="relative">
        <div aria-hidden className="pointer-events-none absolute left-1/2 top-[-120px] h-[520px] w-[1100px] -translate-x-1/2 blur-3xl"
          style={{ background: "radial-gradient(40% 55% at 38% 45%, rgba(59,179,196,0.35), transparent 70%), radial-gradient(38% 50% at 64% 40%, rgba(242,120,92,0.30), transparent 70%)" }} />
        <div className="relative mx-auto max-w-5xl px-5 pb-16 pt-20 text-center sm:px-8 sm:pt-28">
          <span className="pill pill-neutral bg-white/80">OpenAI-compatible LLM gateway · eval-gated routing</span>
          <h1 className="mx-auto mt-6 max-w-4xl text-[40px] font-medium leading-[1.05] tracking-[-0.03em] sm:text-[64px]">
            Pay for the strong model only when the answer <span className="accent-serif">needs</span> it
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-[17px] leading-relaxed">
            routewise sends each support request to the cheapest model expected to pass, checks the answer, and escalates when it fails. Built for a fictional Indian fintech support team.
          </p>
          <div className="mt-9 flex flex-wrap justify-center gap-3">
            <Link href="/app" className="btn-primary">Open dashboard <ArrowRight size={16} /></Link>
            <a href="#evals" className="btn-secondary">See the evals</a>
          </div>
        </div>
        <FadeUp className="relative mx-auto max-w-6xl px-5 pb-10 sm:px-8">
          <div aria-hidden className="absolute inset-x-10 top-10 bottom-0 -z-10 blur-3xl"
            style={{ background: "linear-gradient(90deg, rgba(59,179,196,0.35), transparent 40%, transparent 60%, rgba(242,120,92,0.35))" }} />
          <div className="overflow-hidden rounded-2xl border border-line bg-white shadow-lift">
            <div className="flex items-center gap-1.5 border-b border-line bg-canvas px-4 py-2.5">
              <span className="h-2.5 w-2.5 rounded-full bg-[#e7e9ee]" /><span className="h-2.5 w-2.5 rounded-full bg-[#e7e9ee]" /><span className="h-2.5 w-2.5 rounded-full bg-[#e7e9ee]" />
              <span className="num ml-3 text-[12px] text-muted">localhost:3401/app</span>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/dashboard.png" alt="routewise dashboard: cost saved, latency, escalation and fallback rates, traces" className="block w-full" />
          </div>
        </FadeUp>
      </section>

      <div className="border-y border-line bg-white py-5">
        <div className="flex w-max animate-marquee gap-12 whitespace-nowrap text-[14px] text-muted">
          {[...STACK, ...STACK].map((s, i) => <span key={i}>{s}</span>)}
        </div>
      </div>

      <Section eyebrow="The problem" title={<>Support needs good answers. Finance wants a <span className="accent-serif">smaller</span> bill.</>}>
        <div className="grid gap-4 md:grid-cols-3">
          {[
            [Coins, "Everything goes to the big model", "Tijori Pay's support tool sends triage, extraction, replies and summaries to one strong model. Most of those requests are easy."],
            [ShieldCheck, "A wrong reply is expensive", "Replies about fraud, RBI complaints or charges must follow policy. Asking a customer for an OTP or leaking an internal note is not acceptable."],
            [Timer, "Providers go down", "A free-tier key returns 429 and 503. The support tool should not care which provider answered, only that it did."],
          ].map(([Icon, t, b]) => {
            const I = Icon as typeof Coins;
            return (
              <div key={String(t)} className="card p-6">
                <I size={18} className="text-coral" />
                <h3 className="mt-4 text-[16px] font-medium">{String(t)}</h3>
                <p className="mt-2 text-[14px] leading-relaxed">{String(b)}</p>
              </div>
            );
          })}
        </div>
      </Section>

      <Section id="how" eyebrow="How it works" title={<>One endpoint. A route per task, a <span className="accent-serif">policy</span> per route.</>}>
        <div className="grid gap-4 md:grid-cols-3">
          <div className="card relative overflow-hidden p-6 md:col-span-2">
            <div aria-hidden className="absolute -right-16 -top-16 h-48 w-48 rounded-full blur-2xl" style={{ background: "rgba(59,179,196,0.25)" }} />
            <Split size={18} className="text-teal-ink" />
            <h3 className="mt-4 text-[16px] font-medium">A cheap router before any model call</h3>
            <p className="mt-2 max-w-lg text-[14px] leading-relaxed">Weighted signals from the YAML policy score each request: fraud or RBI words, prompt-injection phrases, Hindi script, long threads. High scores and scores just under the line go strong. The rest try the cheap tier.</p>
            <div className="num mt-5 flex flex-wrap gap-2 text-[12px]">
              {["keywords:fraud +2.0", "devanagari +1.0", "long_input +1.0", "question_count +0.5", "threshold 2.0", "margin 0.5"].map((c) => <span key={c} className="rounded-full border border-line bg-canvas px-2.5 py-1">{c}</span>)}
            </div>
          </div>
          <div className="card p-6">
            <Braces size={18} className="text-teal-ink" />
            <h3 className="mt-4 text-[16px] font-medium">Check, then escalate</h3>
            <p className="mt-2 text-[14px] leading-relaxed">JSON schema, no secret requests, no copied card or Aadhaar numbers, no internal notes, Hindi in Hindi out, every reference number kept in a summary.</p>
          </div>
          <div className="card p-6">
            <GitFork size={18} className="text-coral" />
            <h3 className="mt-4 text-[16px] font-medium">Fallback chains</h3>
            <div className="num mt-4 space-y-1.5 text-[12px]">
              <div className="rounded-lg bg-canvas px-2.5 py-1.5">cheap: flash-lite &gt; gpt-4o-mini</div>
              <div className="rounded-lg bg-canvas px-2.5 py-1.5">strong: flash-lite thinking &gt; flash &gt; haiku</div>
            </div>
          </div>
          <div className="card p-6">
            <Repeat size={18} className="text-coral" />
            <h3 className="mt-4 text-[16px] font-medium">Retries, breaker, idempotency</h3>
            <p className="mt-2 text-[14px] leading-relaxed">Backoff on 429 and 5xx, a breaker per provider, Idempotency-Key replays, an exact cache.</p>
          </div>
          <div className="card p-6">
            <Wallet size={18} className="text-teal-ink" />
            <h3 className="mt-4 text-[16px] font-medium">Daily budget per key</h3>
            <table className="num mt-4 w-full text-[12px]"><tbody>
              <tr className="border-b border-line"><td className="py-1">80% spent</td><td className="text-right">no more escalation</td></tr>
              <tr><td className="py-1">100% spent</td><td className="text-right">429 budget_exceeded</td></tr>
            </tbody></table>
          </div>
        </div>
      </Section>

      <Section id="guardrails" eyebrow="Guardrails" title={<>Nothing fails <span className="accent-serif">quietly</span>.</>}>
        <div className="grid gap-4 md:grid-cols-3">
          {[
            [ShieldCheck, "needs_review, not silence", "If the strong tier also fails a check, the answer comes back with status needs_review and the failed checks, in the response and in the trace. The support tool can hold it for a person."],
            [FileSearch, "A trace for every request", "Route, tier, why it was routed, every attempt and fallback step, tokens, cost and latency in SQLite. Customer text is masked to the last 4 digits of long numbers."],
            [KeyRound, "Read-only by design", "The MCP server opens the database read-only. Admin actions do not exist in the API. Keys are stored as SHA-256 hashes."],
          ].map(([Icon, t, b]) => {
            const I = Icon as typeof ShieldCheck;
            return (
              <div key={String(t)} className="card p-6">
                <I size={18} className="text-teal-ink" />
                <h3 className="mt-4 text-[16px] font-medium">{String(t)}</h3>
                <p className="mt-2 text-[14px] leading-relaxed">{String(b)}</p>
              </div>
            );
          })}
        </div>
      </Section>

      <Section id="evals" eyebrow="Evals" title={<>Measured on prompts I wrote <span className="accent-serif">before</span> the router.</>}>
        {mixed && hard && blind ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <BigNum value={`${mixed.routewise.passed}/${mixed.routewise.cases}`} label={`routewise on both held-out sets (always-strong ${mixed["always-strong"].passed}, always-cheap ${mixed["always-cheap"].passed})`} />
              <BigNum value={`${Math.round((1 - mixed.routewise.cost_vs_strong) * 100)}%`} label="lower cost than always-strong at the same pass rate" />
              <BigNum value={String(hard["always-cheap"].failed_silent)} label={`wrong settlement amounts always-cheap returned without noticing (of ${hard["always-cheap"].cases})`} />
              <BigNum value={String(snap.evals?.live_calls ?? "-")} label="real Gemini calls for every eval run, recorded and replayed" />
            </div>
            <div className="card mt-6 p-5 text-[14px] leading-relaxed">
              <span className="font-medium text-ink">What the numbers say.</span> Two held-out sets, both written and hash-frozen before the router saw them. On the 48 everyday prompts the cheap tier was already enough: always-cheap passed {blind["always-cheap"].passed}/{blind["always-cheap"].cases} and was cheaper than routewise. The 26 hard prompts ask for settlement amounts (working days, bank holidays, caps, conditional refunds) checked against a reference calculator. There always-cheap passed {hard["always-cheap"].passed}/{hard["always-cheap"].cases}, always-strong {hard["always-strong"].passed}/{hard["always-strong"].cases}, and routewise {hard.routewise.passed}/{hard.routewise.cases}, but the hard set alone saves only {Math.round((1 - hard.routewise.cost_vs_strong) * 100)}% because most of it needs the strong tier. Together: strong-tier quality at {Math.round(mixed.routewise.cost_vs_strong * 100)}% of the strong cost.
            </div>
            <div className="card mt-6">
              <div className="border-b border-line px-5 py-4 text-[14px] font-medium">Both held-out sets, 74 prompts</div>
              <EvalTable summary={mixed} />
            </div>
            <div className="card mt-6">
              <div className="border-b border-line px-5 py-4 text-[14px] font-medium">Hard blind set, 26 settlement prompts</div>
              <EvalTable summary={hard} />
            </div>
            <div className="card mt-6">
              <div className="border-b border-line px-5 py-4 text-[14px] font-medium">Blind set, 48 everyday prompts</div>
              <EvalTable summary={blind} />
            </div>
          </>
        ) : null}
        {dev && (
          <div className="card mt-6">
            <div className="border-b border-line px-5 py-4 text-[14px] font-medium">Dev set, 30 prompts (used for tuning)</div>
            <EvalTable summary={dev} />
          </div>
        )}
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          <div className="card p-5">
            <div className="text-[14px] font-medium">Seeded bugs</div>
            <table className="mt-3 w-full text-[13px]"><tbody>
              {Object.entries(snap.seededBugs ?? {}).map(([bug, caught]) => (
                <tr key={bug} className="border-b border-line/70"><td className="num py-2 text-ink">{bug}</td>
                  <td className="py-2 text-right">{caught.length ? <span className="pill pill-ok">caught: {caught.join(", ")}</span> : <span className="pill pill-bad">missed</span>}</td></tr>
              ))}
            </tbody></table>
          </div>
          <div className="card p-5">
            <div className="text-[14px] font-medium">Failure drill: primary killed mid-traffic</div>
            {snap.drill && (
              <table className="num mt-3 w-full text-[13px]"><tbody>
                <tr className="border-b border-line/70"><td className="py-2">failed requests</td><td className="text-right text-ink">{snap.drill.failed_requests} of {snap.drill.requests}</td></tr>
                <tr className="border-b border-line/70"><td className="py-2">served by backup while down</td><td className="text-right text-ink">{snap.drill.served_by_backup_while_down} of {snap.drill.requests_while_primary_down}</td></tr>
                <tr className="border-b border-line/70"><td className="py-2">skipped dead provider at once</td><td className="text-right text-ink">{snap.drill.requests_that_skipped_primary_fast}</td></tr>
                <tr><td className="py-2">back on primary after restore</td><td className="text-right text-ink">{snap.drill.seconds_from_restore_to_primary} s</td></tr>
              </tbody></table>
            )}
          </div>
        </div>
        <p className="num mt-4 text-[12px] text-muted">make eval · make eval-bugs · make drill</p>
      </Section>

      <Section id="run" eyebrow="Run it" title={<>Clone it and run it with <span className="accent-serif">no</span> key.</>}>
        <RunTabs />
      </Section>

      <Section eyebrow="Architecture" title="Where a request goes">
        <Architecture />
        <div className="mt-6 grid gap-4 md:grid-cols-3 text-[14px]">
          <div className="card p-5"><CircuitBoard size={16} className="text-teal-ink" /><p className="mt-3">FastAPI gateway, provider adapters for Gemini, OpenAI and Anthropic, and a mock that replays recorded answers.</p></div>
          <div className="card p-5"><Gauge size={16} className="text-teal-ink" /><p className="mt-3">SQLite for traces, spend, cache and idempotency keys. Prometheus at /metrics. A read-only MCP server.</p></div>
          <div className="card p-5"><Coins size={16} className="text-teal-ink" /><p className="mt-3">Per-customer YAML: providers, prices, tiers, routes, signals, keys and budgets, validated at startup.</p></div>
        </div>
      </Section>

      <footer className="border-t border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-8 text-[13px] sm:px-8">
          <div>Built by Jainam Patel · <a className="hover:text-ink" href="https://www.linkedin.com/in/pateljainam">LinkedIn</a> · <a className="hover:text-ink" href="https://github.com/jainampatel22">GitHub</a></div>
          <div className="text-muted">Fictional customer. No real data.</div>
        </div>
      </footer>
    </div>
  );
}
