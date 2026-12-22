export function Architecture() {
  return (
    <div className="card overflow-x-auto p-6">
      <svg viewBox="0 0 960 300" className="min-w-[760px]" role="img" aria-label="Request flow through routewise">
        <defs>
          <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0 L10 5 L0 10 z" fill="#8a90a0" />
          </marker>
        </defs>
        {[
          [10, 120, 120, "Support tool", "OpenAI SDK"],
          [160, 120, 130, "Auth, budget", "idempotency, cache"],
          [320, 120, 120, "Router", "signals per route"],
          [480, 40, 150, "Cheap tier chain", "flash-lite > backup"],
          [480, 200, 150, "Strong tier chain", "flash-lite thinking > flash"],
          [680, 120, 120, "Checks", "schema, guardrails"],
          [840, 120, 110, "Answer", "+ routewise field"],
        ].map(([x, y, w, a, b]) => (
          <g key={String(a)}>
            <rect x={Number(x)} y={Number(y)} width={Number(w)} height="56" rx="12" fill="#fff" stroke="#e7e9ee" />
            <text x={Number(x) + Number(w) / 2} y={Number(y) + 24} textAnchor="middle" fontSize="13" fill="#14161f">{a}</text>
            <text x={Number(x) + Number(w) / 2} y={Number(y) + 42} textAnchor="middle" fontSize="11" fill="#8a90a0">{b}</text>
          </g>
        ))}
        <g stroke="#8a90a0" strokeWidth="1.4" fill="none" markerEnd="url(#arr)">
          <path d="M130 148 H158" /><path d="M290 148 H318" />
          <path d="M440 140 C 460 100, 460 70, 478 68" /><path d="M440 156 C 460 196, 460 226, 478 228" />
          <path d="M630 68 C 655 70, 660 130, 678 140" /><path d="M630 228 C 655 226, 660 166, 678 156" />
          <path d="M800 148 H838" />
        </g>
        <path d="M740 176 C 740 270, 600 280, 632 240" stroke="#f2785c" strokeWidth="1.4" strokeDasharray="4 4" fill="none" markerEnd="url(#arr)" />
        <text x="690" y="282" fontSize="11" fill="#a3412a">cheap answer fails a check: escalate</text>
        <text x="455" y="112" fontSize="11" fill="#1d6f7b">likely easy</text>
        <text x="455" y="196" fontSize="11" fill="#a3412a">likely hard</text>
        <text x="160" y="214" fontSize="11" fill="#8a90a0">every step written to SQLite traces, /metrics, MCP</text>
      </svg>
    </div>
  );
}
