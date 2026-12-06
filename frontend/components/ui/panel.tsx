import { AlertTriangle, Inbox, Lock } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * A titled working surface: the standard card (near-opaque, hairline border, soft shadow), or the
 * floating glass card. Hierarchy comes from the heading, not from decoration.
 */
export function Panel({
  title,
  description,
  actions,
  variant = "card",
  className,
  children,
}: {
  title?: string;
  description?: string;
  actions?: React.ReactNode;
  variant?: "card" | "glass";
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("min-w-0", variant, className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5 pb-1 sm:px-6 sm:pt-6">
          <div className="min-w-0">
            {title && <h2 className="type-section">{title}</h2>}
            {description && <p className="mt-0.5 max-w-prose text-sm text-muted">{description}</p>}
          </div>
          {actions}
        </header>
      )}
      <div className="px-5 pt-4 pb-5 sm:px-6 sm:pb-6">{children}</div>
    </section>
  );
}

/** Frosted-glass surface for floating cards (the `glass` utility in globals.css). */
export const GLASS = "glass";

/** Alias used by the redesigned dashboard; same component. */
export const DashboardCard = Panel;

const tones = {
  neutral: "bg-surface text-muted border-line",
  ok: "bg-emerald-500/12 text-ok border-emerald-500/20 dark:bg-emerald-500/15",
  warn: "bg-sky-500/12 text-warn border-sky-500/20 dark:bg-amber-500/15",
  danger: "bg-rose-500/12 text-danger border-rose-500/20 dark:bg-rose-500/15",
  trace: "bg-trace/8 text-trace border-trace/20",
};

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof tones; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold", tones[tone])}>
      {children}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-surface", className)} aria-hidden />;
}

export function EmptyState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-dashed border-line px-4 py-5 text-sm">
      <Inbox className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
      <div>
        <p className="font-medium">{title}</p>
        {children && <div className="mt-1 text-muted">{children}</div>}
      </div>
    </div>
  );
}

/** Loading placeholder with a text alternative for assistive technology. */
export function LoadingState({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <div role="status" className={cn("grid gap-2", className)}>
      <span className="sr-only">{label}…</span>
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-24" />
    </div>
  );
}

export function ErrorState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-danger/25 bg-danger/5 px-4 py-4 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      <div>
        <p className="font-medium text-danger">{title}</p>
        {children && <div className="mt-1 text-muted">{children}</div>}
      </div>
    </div>
  );
}

export function PermissionDenied({ children }: { children?: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-line bg-surface px-4 py-4 text-sm">
      <Lock className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
      <div>
        <p className="font-medium">You do not have access to this</p>
        <div className="mt-1 text-muted">{children ?? "Ask the patient to share their data with you from their settings."}</div>
      </div>
    </div>
  );
}
