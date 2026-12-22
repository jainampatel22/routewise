"use client";
import { useEffect, useState } from "react";

export type RouteStats = { requests: number; cheap?: number; strong?: number; escalated: number; cost_usd: number; baseline_usd: number };

export type Stats = {
  requests: number; served: number; errors: number;
  cost_usd: number; baseline_usd: number; saved_usd: number; saved_pct: number;
  p50_ms: number; p95_ms: number;
  escalation_rate: number; fallback_rate: number; cache_hit_rate: number; strong_share: number;
  needs_review: number; by_route: Record<string, RouteStats>; error_codes: Record<string, number>;
  breakers: Record<string, string>; mode: string; customer: string; public_demo?: boolean;
};

export type Trace = {
  id: string; ts: number; key_id: string | null; route: string; tier: string | null; model: string | null;
  decision: string | null; score: number | null; escalation: string | null; status: string;
  input_tokens: number | null; output_tokens: number | null; cost_usd: number; baseline_usd: number;
  latency_ms: number | null; cache_hit: number; fallback: number; error_code: string | null; preview: string;
};

export type TraceDetail = Trace & {
  failures: string[]; answer: string;
  attempts: { tier: string; model: string; ok: boolean; failures: string[]; path: { model: string; outcome: string; retries?: number; error?: string }[] }[];
};

export function useApi<T>(path: string | null, refreshMs = 0): { data: T | null; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    const load = () =>
      fetch(path)
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status} ${r.statusText}`))))
        .then((d) => alive && (setData(d), setError(null)))
        .catch((e) => alive && setError(String(e.message || e)));
    load();
    const t = refreshMs ? setInterval(load, refreshMs) : undefined;
    return () => {
      alive = false;
      if (t) clearInterval(t);
    };
  }, [path, refreshMs]);
  return { data, error };
}

export const usd = (v: number) => (v >= 0.01 ? `$${v.toFixed(4)}` : `$${v.toFixed(6)}`);
export const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
export const ms = (v: number | null | undefined) => (v == null ? "-" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);
