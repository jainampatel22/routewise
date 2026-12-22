"use client";
import { useState } from "react";
import { Check, Copy } from "lucide-react";

const TABS: Record<string, string> = {
  Demo: `git clone <this repo> routewise && cd routewise
make demo          # API on :8401, dashboard on :3401, no key needed
open http://localhost:3401/app`,
  Call: `curl -s localhost:8401/v1/chat/completions \\
  -H "Authorization: Bearer rw-demo-console" \\
  -H "Idempotency-Key: ticket-4411" \\
  -d '{"model": "routewise/reply",
       "messages": [{"role": "user", "content": "how do I freeze my debit card"}]}'`,
  Eval: `make eval          # dev, blind, hard-dev, hard: three strategies, real Gemini answers replayed offline
make eval-bugs     # seeded bugs must be caught
make drill         # kill the primary mid-traffic
make test`,
  Docker: `cp .env.example .env    # GEMINI_API_KEY for live mode, or leave empty for demo
docker compose up --build`,
};

export function RunTabs() {
  const [tab, setTab] = useState("Demo");
  const [copied, setCopied] = useState(false);
  return (
    <div className="card overflow-hidden">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <div className="flex gap-1">
          {Object.keys(TABS).map((t) => (
            <button key={t} onClick={() => setTab(t)}
              className={`rounded-full px-3 py-1.5 text-[13px] ${tab === t ? "bg-navy text-white" : "text-body hover:bg-canvas"}`}>{t}</button>
          ))}
        </div>
        <button onClick={() => { navigator.clipboard?.writeText(TABS[tab]); setCopied(true); setTimeout(() => setCopied(false), 1200); }}
          className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[13px] text-body hover:bg-canvas" aria-label="Copy">
          {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="num overflow-x-auto bg-[#0f1222] p-5 text-[13px] leading-relaxed text-[#d9dcf0]">{TABS[tab]}</pre>
    </div>
  );
}
