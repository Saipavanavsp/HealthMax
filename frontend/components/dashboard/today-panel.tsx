"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Bell, ClipboardList, Info, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { relativeTime } from "@/components/care/care-view";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { agentService } from "@/services/agents";
import { notificationService } from "@/services/notifications";

/** What needs the patient now: unread alerts, approvals bound to them, recent reports, and a quick question. */
export function TodayPanel() {
  const { status } = useLive();
  const router = useRouter();
  const [q, setQ] = useState("");
  const alerts = useQuery({ queryKey: ["notifications", "today"], queryFn: () => notificationService.list({ unreadOnly: true, pageSize: 4 }) });
  const approvals = useQuery({ queryKey: ["agent-approvals"], queryFn: agentService.pendingApprovals });
  const reports = useQuery({ queryKey: ["agent-reports", "dashboard"], queryFn: () => agentService.reports(null) });
  return (
    <Panel
      title="Today"
      description={status === "live" ? "Updates live as readings and notifications arrive." : "Live updates are reconnecting."}
      className="lg:col-span-2"
      actions={<Badge tone={status === "live" ? "ok" : "neutral"}>{status === "live" ? "Live" : "Offline"}</Badge>}
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <section aria-labelledby="today-alerts">
          <h3 id="today-alerts" className="mb-2 text-sm font-semibold">Unread alerts</h3>
          {alerts.isLoading ? <Skeleton className="h-20" /> : alerts.data?.items.length ? (
            <ul className="grid gap-2 text-sm">
              {alerts.data.items.map((n) => (
                <li key={n.id} className="flex items-start gap-2">
                  {n.severity === "urgent" ? <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
                    : n.severity === "attention" ? <Bell className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
                    : <Info className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />}
                  <span>
                    {n.link ? <Link href={n.link} className="font-medium text-trace hover:underline">{n.title}</Link> : <span className="font-medium">{n.title}</span>}
                    <span className="block text-xs text-muted">{relativeTime(n.updated_at)}</span>
                  </span>
                </li>
              ))}
              {alerts.data.total > alerts.data.items.length && (
                <li><Link href="/notifications" className="text-xs font-medium text-trace hover:underline">All {alerts.data.total} unread</Link></li>
              )}
            </ul>
          ) : <EmptyState title="Nothing new" />}
        </section>
        <section aria-labelledby="today-waiting">
          <h3 id="today-waiting" className="mb-2 text-sm font-semibold">Waiting for you</h3>
          {approvals.data?.length ? (
            <p className="flex items-start gap-2 text-sm">
              <ShieldCheck className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
              <span>
                {approvals.data.length} {approvals.data.length === 1 ? "request needs" : "requests need"} your approval.{" "}
                <Link href="/agents/approvals" className="font-medium text-trace hover:underline">Review</Link>
              </span>
            </p>
          ) : <p className="text-sm text-muted">No approvals waiting.</p>}
          <h3 className="mb-2 mt-4 text-sm font-semibold">Recent reports</h3>
          {reports.data?.items.length ? (
            <ul className="grid gap-1 text-sm">
              {reports.data.items.slice(0, 3).map((r) => (
                <li key={r.id} className="flex items-center gap-2">
                  <ClipboardList className="size-4 shrink-0 text-trace" aria-hidden />
                  <Link href={`/reports?report=${r.id}`} className="truncate hover:underline">{r.title}</Link>
                  <span className="ml-auto shrink-0 text-xs text-muted">{relativeTime(r.created_at)}</span>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted"><Link href="/reports" className="text-trace hover:underline">Generate a report</Link></p>}
        </section>
        <section aria-labelledby="today-ask">
          <h3 id="today-ask" className="mb-2 text-sm font-semibold">Ask the assistant</h3>
          <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 3) router.push(`/assistant?q=${encodeURIComponent(q.trim())}`); }}>
            <label htmlFor="today-question" className="sr-only">Question for the assistant</label>
            <input id="today-question" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500}
                   placeholder="How has my sleep been this week?"
                   className="h-10 rounded-md border border-line bg-bg px-3 text-sm focus-visible:outline-2 focus-visible:outline-trace" />
            <div><Button type="submit" size="sm" variant="secondary" disabled={q.trim().length < 3}>Ask</Button></div>
          </form>
        </section>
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
            <li key={p.patient_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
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
