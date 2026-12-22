"use client";
import Link from "next/link";
import { ArrowRight, Gauge, GitFork, PiggyBank, ShieldAlert, Timer } from "lucide-react";
import { TraceTable } from "@/components/app/TraceTable";
import { pct, usd, useApi, type Stats, type Trace } from "@/lib/api";

function Kpi({ label, value, note, icon }: { label: string; value: string | null; note: string; icon: React.ReactNode }) {
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between text-[13px] text-muted">{label}<span className="text-body">{icon}</span></div>
      <div className="num mt-3 whitespace-nowrap text-[26px] font-medium tracking-[-0.03em] text-ink">{value ?? <span className="skeleton inline-block h-8 w-24" />}</div>
      <div className="mt-1 text-[12px] text-muted">{note}</div>
    </div>
  );
}

export default function Overview() {
  const { data: s, error } = useApi<Stats>("/api/stats", 5000);
  const { data: t } = useApi<{ traces: Trace[] }>("/api/traces?limit=12", 5000);
  return (
    <div className="space-y-6">
      {error && <div className="card border-red-200 p-4 text-sm text-red-700">Gateway not reachable ({error}). Start it with make api.</div>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi label="Cost saved vs always-strong" icon={<PiggyBank size={16} />}
          value={s ? `${s.saved_pct}%` : null}
          note={s ? `${usd(s.cost_usd)} spent, ${usd(s.baseline_usd)} estimated baseline` : "loading"} />
        <Kpi label="Latency p50 / p95" icon={<Timer size={16} />}
          value={s ? (s.p95_ms >= 1000 ? `${(s.p50_ms / 1000).toFixed(1)} / ${(s.p95_ms / 1000).toFixed(1)} s` : `${Math.round(s.p50_ms)} / ${Math.round(s.p95_ms)} ms`) : null}
          note={s?.mode === "demo" ? "demo mode: mock replay latency. Real Gemini latency is on Evals" : "model calls only, cache hits excluded"} />
        <Kpi label="Escalation rate" icon={<Gauge size={16} />}
          value={s ? pct(s.escalation_rate) : null} note={s ? `${pct(s.strong_share)} of answers came from the strong tier` : "loading"} />
        <Kpi label="Fallback rate" icon={<GitFork size={16} />}
          value={s ? pct(s.fallback_rate) : null} note="served after a provider failed" />
        <Kpi label="Needs review" icon={<ShieldAlert size={16} />}
          value={s ? String(s.needs_review) : null} note={s ? `failed checks on both tiers; ${s.errors} refused or failed requests` : "loading"} />
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="card xl:col-span-2">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <h2 className="text-[15px] font-medium">Per route</h2>
            <span className="text-[12px] text-muted">{s ? `${s.served} served, cache hit rate ${pct(s.cache_hit_rate)}` : ""}</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-[13px]">
              <thead className="text-muted"><tr className="border-b border-line">
                <th className="px-5 py-3 text-left font-medium">Route</th>
                <th className="px-5 py-3 text-right font-medium">Requests</th>
                <th className="px-5 py-3 text-right font-medium">Cheap</th>
                <th className="px-5 py-3 text-right font-medium">Strong</th>
                <th className="px-5 py-3 text-right font-medium">Escalated</th>
                <th className="px-5 py-3 text-right font-medium">Cost</th>
                <th className="px-5 py-3 text-right font-medium">Baseline</th>
              </tr></thead>
              <tbody>
                {s ? Object.entries(s.by_route).map(([name, r]) => (
                  <tr key={name} className="border-b border-line/70 hover:bg-canvas">
                    <td className="px-5 py-2.5 text-ink">{name}</td>
                    <td className="num px-5 py-2.5 text-right">{r.requests}</td>
                    <td className="num px-5 py-2.5 text-right">{r.cheap ?? 0}</td>
                    <td className="num px-5 py-2.5 text-right">{r.strong ?? 0}</td>
                    <td className="num px-5 py-2.5 text-right">{r.escalated}</td>
                    <td className="num px-5 py-2.5 text-right">{usd(r.cost_usd)}</td>
                    <td className="num px-5 py-2.5 text-right">{usd(r.baseline_usd)}</td>
                  </tr>
                )) : <tr><td colSpan={7} className="p-5"><div className="skeleton h-24" /></td></tr>}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card p-5">
          <h2 className="text-[15px] font-medium">Providers</h2>
          <p className="mt-1 text-[12px] text-muted">Circuit breaker per provider. Open means calls skip it.</p>
          <ul className="mt-4 space-y-2 text-[13px]">
            {s ? Object.entries(s.breakers).map(([name, state]) => (
              <li key={name} className="flex items-center justify-between rounded-xl border border-line px-3 py-2">
                <span className="num text-ink">{name}</span>
                <span className={`pill ${state === "closed" ? "pill-ok" : state === "open" ? "pill-bad" : "pill-warn"}`}>{state.replace("_", " ")}</span>
              </li>
            )) : <div className="skeleton h-32" />}
          </ul>
          <p className="mt-4 text-[12px] text-muted">Baseline cost is an estimate: strong-tier price with output tokens scaled per route, measured on the dev set. The eval page has exact numbers.</p>
        </div>
      </div>

      <div className="card">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <h2 className="text-[15px] font-medium">Recent requests</h2>
          <Link href="/app/traces" className="inline-flex items-center gap-1 text-[13px] text-teal-ink hover:underline">All traces <ArrowRight size={14} /></Link>
        </div>
        <TraceTable traces={t?.traces ?? null} />
      </div>
    </div>
  );
}
