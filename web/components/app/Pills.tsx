export function TierPill({ tier }: { tier: string | null }) {
  if (!tier) return <span className="pill pill-neutral">none</span>;
  return <span className={`pill ${tier === "strong" ? "pill-coral" : "pill-teal"}`}>{tier}</span>;
}

export function StatusPill({ status, cache }: { status: string; cache?: number }) {
  if (cache) return <span className="pill pill-neutral">cache hit</span>;
  if (status === "ok") return <span className="pill pill-ok">ok</span>;
  if (status === "needs_review") return <span className="pill pill-warn">needs review</span>;
  return <span className="pill pill-bad">{status}</span>;
}

export function Empty({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-12 text-center text-sm text-muted">
      <div className="rounded-full bg-canvas p-3 text-body">{icon}</div>
      {text}
    </div>
  );
}
