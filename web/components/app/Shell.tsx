"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Activity, ArrowLeft, FlaskConical, LayoutDashboard, Menu, X } from "lucide-react";
import { Wordmark } from "@/components/Wordmark";
import { useApi, type Stats } from "@/lib/api";

const NAV = [
  { href: "/app", label: "Overview", icon: LayoutDashboard },
  { href: "/app/traces", label: "Traces", icon: Activity },
  { href: "/app/evals", label: "Evals", icon: FlaskConical },
];

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  const { data } = useApi<Stats>("/api/stats", 10000);
  return (
    <div className="flex h-full flex-col">
      <div className="px-5 pt-6">
        <Link href="/" onClick={onNavigate}><Wordmark /></Link>
        <div className="mt-5 rounded-xl border border-line bg-canvas px-3 py-2 text-[13px]">
          <div className="font-medium text-ink">Tijori Pay</div>
          <div className="text-muted">support team · fictional</div>
        </div>
      </div>
      <nav className="mt-6 flex-1 space-y-1 px-3">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/app" ? path === "/app" : path.startsWith(href);
          return (
            <Link key={href} href={href} onClick={onNavigate}
              className={`flex items-center gap-3 rounded-full px-3 py-2 text-sm transition ${active ? "bg-teal-soft font-medium text-teal-ink" : "text-body hover:bg-canvas"}`}>
              <Icon size={16} /> {label}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-3 px-5 pb-6 text-[13px]">
        <span className={`pill ${data?.mode === "live" ? "pill-teal" : "pill-neutral"}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${data?.mode === "live" ? "bg-teal" : "bg-slate-400"}`} />
          {data ? (data.mode === "live" ? "Live mode" : "Demo mode: recorded Gemini answers") : "Connecting"}
        </span>
        {data?.public_demo ? <p className="text-[12px] leading-snug text-muted">Public demo: data resets when the server restarts.</p> : null}
        <Link href="/" className="flex items-center gap-2 text-muted hover:text-ink"><ArrowLeft size={14} /> Back to site</Link>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  const title = NAV.find((n) => (n.href === "/app" ? path === "/app" : path.startsWith(n.href)))?.label ?? "Overview";
  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="fixed inset-y-0 left-0 hidden w-60 border-r border-line bg-white lg:block"><Nav /></aside>
      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
        <Wordmark />
        <button aria-label="Open menu" onClick={() => setOpen(true)} className="rounded-full border border-line p-2"><Menu size={16} /></button>
      </div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-ink/30" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 bg-white shadow-lift">
            <button aria-label="Close menu" onClick={() => setOpen(false)} className="absolute right-3 top-5 rounded-full p-2 text-muted"><X size={16} /></button>
            <Nav onNavigate={() => setOpen(false)} />
          </div>
        </div>
      )}
      <main className="relative">
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-64 opacity-60"
          style={{ background: "radial-gradient(40% 80% at 30% 0%, rgba(59,179,196,0.12), transparent 70%), radial-gradient(35% 70% at 70% 0%, rgba(242,120,92,0.10), transparent 70%)" }} />
        <div className="relative mx-auto max-w-[1280px] px-5 py-8 sm:px-8">
          <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-[13px] text-muted">Tijori Pay / {title}</div>
              <h1 className="mt-1 text-2xl font-medium tracking-[-0.03em]">{title}</h1>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-[13px] sm:inline-flex">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-navy text-[10px] text-white">PL</span>
                Platform lead
              </span>
              <Link href="/app/traces" className="btn-primary btn-sm">Open traces</Link>
            </div>
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
