"use client";
import { FlaskConical } from "lucide-react";
import { EvalTable, type SetSummary } from "@/components/EvalTable";
import { Empty } from "@/components/app/Pills";
import { useApi } from "@/lib/api";

type Evals = { available: boolean; dev?: SetSummary; blind?: SetSummary; hard?: SetSummary; "hard-dev"?: SetSummary; mixed?: SetSummary; live_calls?: number; models?: { cheap: string; strong: string } };

function SetCard({ title, sub, summary }: { title: string; sub: string; summary: SetSummary }) {
  return (
    <div className="card">
      <div className="border-b border-line px-5 py-4">
        <h2 className="text-[15px] font-medium">{title}</h2>
        <p className="mt-1 text-[12px] text-muted">{sub}</p>
      </div>
      <EvalTable summary={summary} />
      <div className="px-5 py-3 text-[12px] text-muted">
        Per route, routewise: {Object.entries(summary.routewise.by_route).map(([k, v]) => `${k} ${v}`).join(" · ")}
      </div>
    </div>
  );
}

export default function EvalsPage() {
  const { data } = useApi<Evals>("/api/evals");
  if (!data) return <div className="card p-5"><div className="skeleton h-40" /></div>;
  if (!data.available || !data.dev) return <div className="card"><Empty icon={<FlaskConical size={18} />} text="No eval results yet. Run make eval." /></div>;
  return (
    <div className="space-y-6">
      <div className="card p-5 text-[13px] leading-relaxed">
        <p className="text-ink">Same prompts, three strategies, real Gemini answers.</p>
        <p className="mt-1">Cheap tier: {data.models?.cheap}. Strong tier: {data.models?.strong}. Every answer was recorded from a real call and replayed, so <code className="num">make eval</code> gives these numbers offline. Real Gemini calls made for all eval runs so far: <span className="num text-ink">{data.live_calls}</span>. A pass needs every deterministic check in the case to pass. &quot;Flagged&quot; means the gateway returned the failed answer marked needs_review; &quot;silent&quot; means it did not notice.</p>
      </div>
      {data.mixed && (
        <div className="card border-teal-200 bg-teal-soft/30 p-5 text-[13px] leading-relaxed">
          <span className="font-medium text-ink">What routing adds.</span> On the everyday blind set the cheap tier passed everything, so routing only saved money against always-strong. The hard set adds settlement math (working days, holidays, caps, conditional refunds) where the cheap tier got {data.hard ? data.hard["always-cheap"].cases - data.hard["always-cheap"].passed : "several"} of {data.hard?.["always-cheap"].cases} amounts wrong without noticing. On both sets together, routewise matched always-strong on pass rate at {Math.round(data.mixed.routewise.cost_vs_strong * 100)}% of its cost. On the hard set alone the saving is small, because most of it needs the strong tier.
        </div>
      )}
      {data.mixed && <SetCard title="Mixed traffic: blind + hard (74 prompts)" sub="Both held-out sets scored together." summary={data.mixed} />}
      {data.hard && <SetCard title="Hard blind set (26 prompts)" sub="Settlement amounts with exact expected values from a reference calculator. Hash-frozen before any run, never used for tuning." summary={data.hard} />}
      {data.blind && <SetCard title="Blind set (48 prompts)" sub="Written and hash-frozen before any gateway code. Never used for tuning. Always-cheap passed every case here." summary={data.blind} />}
      {data["hard-dev"] && <SetCard title="Hard dev set (12 prompts)" sub="Used to pick the settle route's router signals." summary={data["hard-dev"]} />}
      <SetCard title="Dev set (30 prompts)" sub="Used to tune the router signals and thresholds." summary={data.dev} />
    </div>
  );
}
