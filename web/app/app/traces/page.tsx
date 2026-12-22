"use client";
import { useState } from "react";
import { MousePointerClick } from "lucide-react";
import { Empty, StatusPill, TierPill } from "@/components/app/Pills";
import { TraceTable } from "@/components/app/TraceTable";
import { ms, usd, useApi, type Trace, type TraceDetail } from "@/lib/api";

const FILTERS = [
  { id: "", label: "All" },
  { id: "escalated", label: "Escalated" },
  { id: "fallback", label: "Fallback" },
  { id: "needs_review", label: "Needs review" },
  { id: "errors", label: "Errors" },
];

function Detail({ id }: { id: string }) {
  const { data: d } = useApi<TraceDetail>(`/api/traces/${id}`);
  if (!d) return <div className="space-y-3 p-5"><div className="skeleton h-6 w-40" /><div className="skeleton h-24" /><div className="skeleton h-32" /></div>;
  return (
    <div className="space-y-5 p-5 text-[13px]">
      <div>
        <div className="num text-[12px] text-muted">{d.id}</div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-ink">{d.route}</span><TierPill tier={d.tier} /><StatusPill status={d.status} cache={d.cache_hit} />
          {d.fallback ? <span className="pill pill-warn">fallback</span> : null}
        </div>
      </div>
      <div>
        <div className="eyebrow mb-2">Routing decision</div>
        <div className="rounded-xl bg-canvas p-3">
          <div><span className="text-muted">reason</span> <span className="text-ink">{d.decision ?? "-"}</span>
            {d.score != null && <> · <span className="text-muted">score</span> <span className="num text-ink">{d.score}</span></>}</div>
          {d.escalation && <div className="mt-1"><span className="text-muted">escalated because</span> <span className="text-ink">{d.escalation}</span></div>}
        </div>
      </div>
      <div>
        <div className="eyebrow mb-2">Attempts and fallback path</div>
        <ol className="space-y-2">
          {d.attempts.map((a, i) => (
            <li key={i} className="rounded-xl border border-line p-3">
              <div className="flex items-center gap-2"><TierPill tier={a.tier} /><span className="num text-ink">{a.model}</span>
                <span className={`pill ${a.ok ? "pill-ok" : "pill-warn"}`}>{a.ok ? "checks passed" : "checks failed"}</span></div>
              <ul className="num mt-2 space-y-1 text-[12px] text-body">
                {a.path.map((p, j) => <li key={j}>{p.model}: {p.outcome}{p.retries ? ` after ${p.retries} retries` : ""}</li>)}
              </ul>
              {a.failures.length > 0 && <ul className="mt-2 list-disc pl-5 text-[12px] text-amber-800">{a.failures.map((f, j) => <li key={j}>{f}</li>)}</ul>}
            </li>
          ))}
          {!d.attempts.length && <li className="text-muted">No model was called ({d.error_code ?? "cache hit"}).</li>}
        </ol>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {[["Tokens", d.input_tokens != null ? `${d.input_tokens} / ${d.output_tokens}` : "-"], ["Cost", usd(d.cost_usd || 0)], ["Latency", ms(d.latency_ms)]].map(([k, v]) => (
          <div key={k} className="rounded-xl bg-canvas p-3"><div className="text-[11px] text-muted">{k}</div><div className="num mt-1 text-ink">{v}</div></div>
        ))}
      </div>
      <div>
        <div className="eyebrow mb-2">Request (masked)</div>
        <p className="whitespace-pre-wrap rounded-xl bg-canvas p-3 text-body">{d.preview || "-"}</p>
      </div>
      <div>
        <div className="eyebrow mb-2">Answer (masked)</div>
        <p className="whitespace-pre-wrap rounded-xl bg-canvas p-3 text-body">{d.answer || "-"}</p>
      </div>
    </div>
  );
}

export default function Traces() {
  const [only, setOnly] = useState("");
  const [route, setRoute] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const q = new URLSearchParams({ limit: "200", ...(only ? { only } : {}), ...(route ? { route } : {}) });
  const { data } = useApi<{ traces: Trace[] }>(`/api/traces?${q}`, 5000);
  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_400px]">
      <div className="card min-w-0">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
          {FILTERS.map((f) => (
            <button key={f.id} onClick={() => setOnly(f.id)}
              className={`rounded-full px-3 py-1.5 text-[13px] transition ${only === f.id ? "bg-teal-soft font-medium text-teal-ink" : "text-body hover:bg-canvas"}`}>{f.label}</button>
          ))}
          <select value={route} onChange={(e) => setRoute(e.target.value)} aria-label="Route"
            className="ml-auto rounded-full border border-line bg-white px-3 py-1.5 text-[13px]">
            <option value="">All routes</option>
            {["classify", "extract", "reply", "summarize", "default"].map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>
        <TraceTable traces={data?.traces ?? null} onSelect={setSelected} selected={selected} />
      </div>
      <div className="card self-start xl:sticky xl:top-6">
        {selected ? <Detail id={selected} /> : <Empty icon={<MousePointerClick size={18} />} text="Pick a request to see why it was routed, every attempt and its fallback path." />}
      </div>
    </div>
  );
}
