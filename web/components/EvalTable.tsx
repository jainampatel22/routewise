export type StrategyRow = {
  cases: number; passed: number; pass_rate: number; cost_usd: number; cost_vs_strong: number;
  p50_ms: number; p95_ms: number; strong_share: number; escalated: number; errors: number;
  failed_flagged: number; failed_silent: number; by_route: Record<string, string>;
};
export type SetSummary = Record<"always-cheap" | "always-strong" | "routewise", StrategyRow>;

const LABEL: Record<string, string> = {
  "always-cheap": "Always cheap",
  "always-strong": "Always strong",
  routewise: "routewise",
};

export function EvalTable({ summary }: { summary: SetSummary }) {
  const rows = (["always-cheap", "always-strong", "routewise"] as const).map((k) => [k, summary[k]] as const);
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-[13px]">
        <thead className="text-muted">
          <tr className="border-b border-line">
            <th className="px-5 py-3 text-left font-medium">Strategy</th>
            <th className="px-5 py-3 text-right font-medium">Passed</th>
            <th className="px-5 py-3 text-right font-medium">Pass rate</th>
            <th className="px-5 py-3 text-right font-medium">Cost (USD)</th>
            <th className="px-5 py-3 text-right font-medium">Cost vs strong</th>
            <th className="px-5 py-3 text-right font-medium">p50 / p95</th>
            <th className="px-5 py-3 text-right font-medium">Strong share</th>
            <th className="px-5 py-3 text-right font-medium">Fails flagged / silent</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([k, r]) => (
            <tr key={k} className={`border-b border-line/70 ${k === "routewise" ? "bg-teal-soft/40" : ""}`}>
              <td className="px-5 py-3 font-medium text-ink">{LABEL[k]}</td>
              <td className="num px-5 py-3 text-right">{r.passed}/{r.cases}</td>
              <td className="num px-5 py-3 text-right text-ink">{r.pass_rate.toFixed(3)}</td>
              <td className="num px-5 py-3 text-right">{r.cost_usd.toFixed(6)}</td>
              <td className="num px-5 py-3 text-right">{r.cost_vs_strong.toFixed(3)}</td>
              <td className="num px-5 py-3 text-right">{(r.p50_ms / 1000).toFixed(1)} s / {(r.p95_ms / 1000).toFixed(1)} s</td>
              <td className="num px-5 py-3 text-right">{(r.strong_share * 100).toFixed(0)}%</td>
              <td className="num px-5 py-3 text-right">{r.failed_flagged} / {r.failed_silent}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
