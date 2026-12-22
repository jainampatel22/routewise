"use client";
import { Inbox } from "lucide-react";
import { ms, usd, type Trace } from "@/lib/api";
import { Empty, StatusPill, TierPill } from "./Pills";

export function TraceTable({ traces, onSelect, selected }: { traces: Trace[] | null; onSelect?: (id: string) => void; selected?: string | null }) {
  if (!traces) {
    return <div className="space-y-2 p-4">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-8" />)}</div>;
  }
  if (!traces.length) return <Empty icon={<Inbox size={18} />} text="No requests yet. Run make seed or send one to /v1/chat/completions." />;
  return (
    <div className="max-h-[560px] overflow-auto">
      <table className="w-full min-w-[860px] whitespace-nowrap text-left text-[13px]">
        <thead className="sticky top-0 z-10 bg-white text-muted">
          <tr className="border-b border-line">
            <th className="px-4 py-3 font-medium">Time</th>
            <th className="px-4 py-3 font-medium">Route</th>
            <th className="px-4 py-3 font-medium">Tier</th>
            <th className="px-4 py-3 font-medium">Model</th>
            <th className="px-4 py-3 font-medium">Why</th>
            <th className="px-4 py-3 font-medium">Status</th>
            <th className="px-4 py-3 text-right font-medium">Tokens</th>
            <th className="px-4 py-3 text-right font-medium">Cost</th>
            <th className="px-4 py-3 text-right font-medium">Latency</th>
          </tr>
        </thead>
        <tbody>
          {traces.map((t) => (
            <tr key={t.id} onClick={() => onSelect?.(t.id)}
              className={`cursor-pointer border-b border-line/70 transition hover:bg-canvas ${selected === t.id ? "bg-teal-soft/40" : ""}`}>
              <td className="num whitespace-nowrap px-4 py-2.5 text-muted">{new Date(t.ts * 1000).toLocaleTimeString("en-IN", { hour12: false })}</td>
              <td className="px-4 py-2.5 text-ink">{t.route}</td>
              <td className="px-4 py-2.5"><TierPill tier={t.error_code ? null : t.tier} /></td>
              <td className="num px-4 py-2.5">{t.model ?? "-"}{t.fallback ? <span className="pill pill-warn ml-2">fallback</span> : null}</td>
              <td className="px-4 py-2.5 text-body">{t.error_code ?? t.escalation ?? t.decision ?? "-"}</td>
              <td className="px-4 py-2.5"><StatusPill status={t.status} cache={t.cache_hit} /></td>
              <td className="num px-4 py-2.5 text-right">{t.input_tokens != null ? `${t.input_tokens} / ${t.output_tokens}` : "-"}</td>
              <td className="num px-4 py-2.5 text-right">{usd(t.cost_usd || 0)}</td>
              <td className="num px-4 py-2.5 text-right">{ms(t.latency_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
