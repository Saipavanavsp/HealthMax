import Link from "next/link";
import { cn } from "@/lib/utils";

/** Wordmark: a red pulse stroke through a soft rounded square. */
export function Logo({ className, href = "/" }: { className?: string; href?: string }) {
  return (
    <Link href={href} className={cn("inline-flex items-center gap-2.5 font-display text-lg font-medium tracking-tight", className)}>
      <svg viewBox="0 0 28 28" className="size-7" aria-hidden>
        <rect width="28" height="28" rx="9" fill="currentColor" opacity="0.08" />
        <path
          d="M4 15h5l2-6 3.5 11 2.5-7 1.5 2H24"
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span>HealthMax</span>
    </Link>
  );
}

/** Always-visible statement of what the product is not. */
export function SafetyNotice({ className }: { className?: string }) {
  return (
    <p className={cn("text-xs text-muted", className)}>
      HealthMax AI provides informational decision support. It does not diagnose, treat or replace a clinician. In an
      emergency, contact your local emergency number.
    </p>
  );
}
