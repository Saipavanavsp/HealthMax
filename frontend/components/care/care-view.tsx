"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Bot, ClipboardList, LineChart, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { useLive } from "@/components/providers/live-provider";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { cn, formatDateTime, roleLabel } from "@/lib/utils";
import { notificationService } from "@/services/notifications";
import type { CarePatient } from "@/types/notifications";

const PRIORITY = [
  { label: "Nothing flagged", tone: "ok" },
  { label: "No recent data", tone: "neutral" },
  { label: "Worth a look", tone: "warn" },
  { label: "Needs review", tone: "danger" },
] as const;

export function relativeTime(iso: string | null, now = Date.now()): string {
  if (!iso) return "never";
  const mins = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

/** Caregiver and professional centre: everyone who shares data with you, most in need of attention first. */
export function CareView() {
  const { status, lastReadings } = useLive();
  const q = useQuery({
    queryKey: ["care-overview"],
    queryFn: notificationService.care,
    refetchInterval: status === "live" ? false : 60_000,
  });
  return (
    <>
      <PageHeader
        title="Care centre"
        description="Everyone who shares their health data with you, with what may need your attention first. Counts are highlights, not a measure of how unwell anyone is."
      />
      <p className="mb-4 flex items-center gap-2 text-sm text-muted" aria-live="polite">
        <span className={cn("size-2 rounded-full", status === "live" ? "bg-ok" : "bg-warn")} aria-hidden />
        {status === "live" ? "Updates as new readings arrive." : "Live updates are reconnecting; refreshing every minute."}
      </p>
      {q.isLoading && <Skeleton className="h-64" />}
      {q.data?.patients.length === 0 && (
        <EmptyState title="No patients have shared data with you yet">A patient can grant access from their settings using your account email.</EmptyState>
      )}
      <ul className="grid gap-4 md:grid-cols-2" aria-label="Patients">
        {q.data?.patients.map((p) => <PatientCard key={p.patient_id} p={p} fresh={!!lastReadings[p.patient_id]} />)}
      </ul>
      {q.data && <p className="mt-6 text-xs text-muted">{q.data.notice} Loaded {formatDateTime(q.data.generated_at)}.</p>}
    </>
  );
}

function PatientCard({ p, fresh }: { p: CarePatient; fresh: boolean }) {
  const pr = PRIORITY[Math.min(3, Math.max(0, p.priority))];
  const qs = `?patient=${p.patient_id}`;
  const oor = Object.entries(p.out_of_range_24h);
  return (
    <li>
      <Panel
        title={p.full_name}
        description={`${p.relationship ? roleLabel(p.relationship) : "You"} · last reading ${relativeTime(p.last_reading_at)}${p.includes_simulated ? " (simulated data)" : ""}`}
        actions={<Badge tone={pr.tone}>{pr.label}</Badge>}
        className={cn(p.priority === 3 && "border-danger/50")}
      >
        {p.attention.length > 0 ? (
          <ul className="grid gap-1 text-sm">
            {p.attention.map((a) => (
              <li key={a} className="flex items-start gap-2">
                <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", a.includes("fall-like") ? "text-danger" : "text-warn")} aria-hidden />
                {a}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">Nothing flagged in the last 24 hours.</p>
        )}
        {oor.length > 0 && (
          <p className="mt-2 flex flex-wrap gap-1.5 text-xs">
            {oor.map(([label, n]) => <Badge key={label} tone="warn">{label}: {n}</Badge>)}
          </p>
        )}
        <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
          <div className="rounded-xl bg-surface px-2 py-2.5">
            <dd className="type-metric text-xl">{p.readings_24h}</dd>
            <dt className="type-label">Readings (24 h)</dt>
          </div>
          <div className="rounded-xl bg-surface px-2 py-2.5">
            <dd className="type-metric text-xl">{p.unread_notifications}</dd>
            <dt className="type-label">Unread alerts</dt>
          </div>
          <div className="rounded-xl bg-surface px-2 py-2.5">
            <dd className="pt-1 text-sm font-semibold">{p.ai_consent ? "Given" : "Not given"}</dd>
            <dt className="type-label">AI consent</dt>
          </div>
        </dl>
        {fresh && <p className="mt-2 text-xs text-trace">New readings arrived while this page was open.</p>}
        <nav aria-label={`Open ${p.full_name}'s pages`} className="mt-4 flex flex-wrap gap-2 text-sm">
          <QuickLink href={`/monitoring${qs}`} icon={LineChart}>Readings</QuickLink>
          <QuickLink href={`/fall-detection${qs}`} icon={ShieldAlert}>Fall-like events{p.pending_fall_reviews ? ` (${p.pending_fall_reviews})` : ""}</QuickLink>
          <QuickLink href={p.latest_report_id ? `/reports${qs}&report=${p.latest_report_id}` : `/reports${qs}`} icon={ClipboardList}>Reports</QuickLink>
          <QuickLink href={`/assistant${qs}`} icon={Bot}>Ask the assistant</QuickLink>
        </nav>
      </Panel>
    </li>
  );
}

function QuickLink({ href, icon: Icon, children }: { href: string; icon: React.ComponentType<{ className?: string }>; children: React.ReactNode }) {
  return (
    <Link href={href} className="pressable inline-flex items-center gap-1.5 rounded-full border border-line bg-bg px-3 py-1.5 hover:bg-surface">
      <Icon className="size-4 text-trace" aria-hidden />
      {children}
    </Link>
  );
}
