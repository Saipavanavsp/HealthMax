import { Logo, SafetyNotice } from "@/components/brand";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh gap-3 p-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden rounded-3xl border border-line bg-bg p-10 shadow-card lg:flex">
        <Logo className="text-fg" />
        <div className="relative">
          <svg viewBox="0 0 480 120" className="mb-10 w-full max-w-md" aria-hidden>
            <path d="M0 70 H150 L170 40 L192 100 L214 20 L236 84 L252 70 H480" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M0 70 H480" stroke="var(--line)" strokeWidth="1" />
          </svg>
          <blockquote className="max-w-md font-display text-4xl leading-tight font-medium tracking-tight">
            Your data, your care team, your decision.
          </blockquote>
          <p className="mt-4 max-w-md text-muted">Every view of a patient record is permissioned and logged.</p>
        </div>
        <SafetyNotice className="max-w-md" />
      </aside>
      <main className="flex items-center justify-center rounded-3xl px-6 py-12">
        <div className="w-full max-w-md">
          <Logo className="mb-10 lg:hidden" />
          {children}
        </div>
      </main>
    </div>
  );
}
