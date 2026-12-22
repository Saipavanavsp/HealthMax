"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowUpRight, Bell, Bot, ClipboardList, FileText, Info, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { RUN_STATUS, runTitle } from "@/components/agents/labels";
import { relativeTime } from "@/components/care/care-view";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import { agentService } from "@/services/agents";
import { documentService } from "@/services/documents";
import { notificationService } from "@/services/notifications";

interface TimelineEntry {
  key: string;
  at: string;
  title: string;
  href?: string | null;
  kind: "urgent" | "attention" | "info" | "report" | "workflow" | "document";
  /** Extra words after the kind, e.g. a workflow's status. */
  note?: string;
}

const KIND_ICON = {
  urgent: { Icon: AlertTriangle, cls: "bg-danger/10 text-danger", label: "Urgent alert" },
  attention: { Icon: Bell, cls: "bg-warn/10 text-warn", label: "Alert" },
  info: { Icon: Info, cls: "bg-surface text-muted", label: "Notice" },
  report: { Icon: ClipboardList, cls: "bg-surface text-fg", label: "Report" },
  workflow: { Icon: Bot, cls: "bg-surface text-fg", label: "Assistant request" },
  document: { Icon: FileText, cls: "bg-surface text-fg", label: "Document" },
} as const;

/** Vertical list of recent events, newest first; every entry names its kind in text, not only by colour. */
export function ActivityTimeline({ entries }: { entries: TimelineEntry[] }) {
  return (
    <ol className="relative grid gap-4 before:absolute before:top-2 before:bottom-2 before:left-[15px] before:w-px before:bg-line">
      {entries.map((e) => {
        const { Icon, cls, label } = KIND_ICON[e.kind];
        return (
          <li key={e.key} className="relative flex items-start gap-3 text-sm">
            <span className={cn("relative z-10 inline-flex size-8 shrink-0 items-center justify-center rounded-full ring-4 ring-bg", cls)}>
              <Icon className="size-3.5" aria-hidden />
            </span>
            <span className="min-w-0 pt-1">
              <span className="sr-only">{label}: </span>
              {e.href ? (
                <Link href={e.href} className="font-medium hover:underline">{e.title}</Link>
              ) : (
                <span className="font-medium">{e.title}</span>
              )}
              <span className="block text-xs text-muted">
                {label}{e.note ? `, ${e.note.toLowerCase()}` : ""} · {relativeTime(e.at)}
              </span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** What needs the patient now: recent alerts and reports, approvals bound to them, and a quick question. */
export function TodayPanel() {
  const { status } = useLive();
  const router = useRouter();
  const [q, setQ] = useState("");
  const alerts = useQuery({ queryKey: ["notifications", "today"], queryFn: () => notificationService.list({ unreadOnly: true, pageSize: 4 }) });
  const approvals = useQuery({ queryKey: ["agent-approvals"], queryFn: agentService.pendingApprovals });
  const reports = useQuery({ queryKey: ["agent-reports", "dashboard"], queryFn: () => agentService.reports(null) });
  const runs = useQuery({ queryKey: ["agent-runs", "dashboard"], queryFn: () => agentService.runs({ pageSize: 3 }) });
  const documents = useQuery({ queryKey: ["documents", "dashboard"], queryFn: () => documentService.list({ scope: "patient" }) });

  const entries: TimelineEntry[] = [
    ...(alerts.data?.items ?? []).map((n) => ({
      key: `n-${n.id}`,
      at: n.updated_at,
      title: n.title,
      href: n.link,
      kind: (n.severity === "urgent" ? "urgent" : n.severity === "attention" ? "attention" : "info") as TimelineEntry["kind"],
    })),
    ...(reports.data?.items ?? []).slice(0, 3).map((r) => ({
      key: `r-${r.id}`,
      at: r.created_at,
      title: r.title,
      href: `/reports?report=${r.id}`,
      kind: "report" as const,
    })),
    ...(runs.data?.items ?? []).map((r) => ({
      key: `w-${r.id}`,
      at: r.created_at,
      title: runTitle(r),
      href: `/agents/runs/${r.id}`,
      kind: "workflow" as const,
      note: RUN_STATUS[r.status].label,
    })),
    ...(documents.data?.items ?? []).slice(0, 3).map((d) => ({
      key: `d-${d.id}`,
      at: d.created_at,
      title: d.title,
      href: "/documents",
      kind: "document" as const,
    })),
  ]
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 8);

  return (
    <Panel
      title="Today"
      description={status === "live" ? "Updates live as readings and notifications arrive." : "Live updates are reconnecting."}
      className="xl:col-span-2"
      actions={<Badge tone={status === "live" ? "ok" : "neutral"}>{status === "live" ? "Live" : "Offline"}</Badge>}
    >
      <div className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
        <section aria-labelledby="today-activity">
          <h3 id="today-activity" className="mb-3 text-sm font-medium">Recent activity</h3>
          {alerts.isLoading || reports.isLoading ? (
            <Skeleton className="h-28" />
          ) : entries.length ? (
            <>
              <ActivityTimeline entries={entries} />
              {(alerts.data?.total ?? 0) > (alerts.data?.items.length ?? 0) && (
                <Link href="/notifications" className="mt-3 inline-block text-xs font-medium text-trace hover:underline">
                  All {alerts.data?.total} unread
                </Link>
              )}
            </>
          ) : (
            <EmptyState title="Nothing new">New alerts, reports, assistant requests and uploaded documents appear here.</EmptyState>
          )}
        </section>
        <div className="grid content-start gap-6">
          <section aria-labelledby="today-waiting">
            <h3 id="today-waiting" className="mb-2 text-sm font-medium">Waiting for you</h3>
            {approvals.data?.length ? (
              <Link href="/agents/approvals" className="flex items-center gap-3 rounded-xl border border-warn/30 bg-warn/8 px-3 py-2.5 text-sm hover:bg-warn/12">
                <ShieldCheck className="size-4 shrink-0 text-warn" aria-hidden />
                <span className="flex-1">
                  {approvals.data.length} {approvals.data.length === 1 ? "request needs" : "requests need"} your approval.
                </span>
                <ArrowUpRight className="size-4 text-muted" aria-hidden />
              </Link>
            ) : (
              <p className="text-sm text-muted">No approvals waiting.</p>
            )}
            {!reports.data?.items.length && !reports.isLoading && (
              <p className="mt-2 text-sm text-muted">
                <Link href="/reports" className="text-trace hover:underline">Generate a report</Link>
              </p>
            )}
          </section>
          <section aria-labelledby="today-ask">
            <h3 id="today-ask" className="mb-2 text-sm font-medium">Ask the assistant</h3>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (q.trim().length >= 3) router.push(`/assistant?q=${encodeURIComponent(q.trim())}`);
              }}
            >
              <label htmlFor="today-question" className="sr-only">Question for the assistant</label>
              <input
                id="today-question"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                maxLength={500}
                placeholder="How has my sleep been this week?"
                className="h-10 min-w-0 flex-1 rounded-full border border-line bg-bg px-4 text-sm placeholder:text-muted focus-visible:outline-2 focus-visible:outline-ring"
              />
              <Button type="submit" size="md" disabled={q.trim().length < 3}>Ask</Button>
            </form>
            <p className="mt-2 text-xs text-muted">Answers are informational and cite their sources. They are not a diagnosis.</p>
          </section>
        </div>
      </div>
    </Panel>
  );
}

/** Caregivers and professionals: the patients most in need of attention, from the care centre. */
export function CareSummaryPanel() {
  const q = useQuery({ queryKey: ["care-overview"], queryFn: notificationService.care });
  const top = (q.data?.patients ?? []).filter((p) => p.priority > 0).slice(0, 3);
  return (
    <Panel
      title="Care centre"
      description="Patients with something that may need your attention."
      className="lg:col-span-2"
      actions={<Button asChild variant="secondary" size="sm"><Link href="/care">Open care centre</Link></Button>}
    >
      {q.isLoading ? <Skeleton className="h-20" /> : top.length === 0 ? (
        <EmptyState title={q.data?.patients.length ? "Nothing flagged for your patients" : "No patients have shared data with you yet"} />
      ) : (
        <ul className="divide-y divide-line text-sm">
          {top.map((p) => (
            <li key={p.patient_id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <span>
                <span className="font-medium">{p.full_name}</span>
                <span className="block text-muted">{p.attention[0]}</span>
              </span>
              <span className="flex items-center gap-2">
                <Badge tone={p.priority === 3 ? "danger" : p.priority === 2 ? "warn" : "neutral"}>{p.attention.length} {p.attention.length === 1 ? "item" : "items"}</Badge>
                <Link href={`/monitoring?patient=${p.patient_id}`} className="text-trace hover:underline">Review</Link>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
