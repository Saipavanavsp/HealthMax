"use client";

import { useLive } from "@/components/providers/live-provider";
import { cn } from "@/lib/utils";

const TEXT = {
  live: "Live",
  connecting: "Connecting…",
  reconnecting: "Reconnecting…",
  off: "Live updates off",
} as const;

/** Connection state of the live stream, plus when new readings for ``patientId`` last arrived (if any). */
export function LiveStatus({ patientId, className }: { patientId?: string | null; className?: string }) {
  const { status, lastReadings } = useLive();
  const last = patientId ? lastReadings[patientId] : undefined;
  return (
    <p className={cn("inline-flex items-center gap-2 text-sm text-muted", className)} role="status" aria-live="polite">
      <span className={cn("size-2 rounded-full", status === "live" ? "animate-pulse bg-ok" : status === "off" ? "bg-line" : "bg-warn")} aria-hidden />
      {TEXT[status]}
      {last && <span>· new readings at {new Date(last).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
    </p>
  );
}
