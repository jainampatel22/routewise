export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 text-[17px] font-medium tracking-[-0.03em] text-ink ${className}`}>
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden>
        <circle cx="4" cy="10" r="2.5" fill="#1b1e3a" />
        <path d="M6.5 10 C 10 10, 10 4, 15 4" stroke="#3bb3c4" strokeWidth="2" fill="none" strokeLinecap="round" />
        <path d="M6.5 10 C 10 10, 10 16, 15 16" stroke="#f2785c" strokeWidth="2" fill="none" strokeLinecap="round" />
        <circle cx="16" cy="4" r="2" fill="#3bb3c4" />
        <circle cx="16" cy="16" r="2" fill="#f2785c" />
      </svg>
      routewise
    </span>
  );
}
