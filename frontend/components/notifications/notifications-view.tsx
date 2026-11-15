"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, CheckCheck, Info } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { cn, formatDateTime } from "@/lib/utils";
import { notificationService } from "@/services/notifications";
import type { NotificationKind, NotificationPreferences, NotificationRead } from "@/types/notifications";

export const KIND_LABEL: Record<NotificationKind, string> = {
  threshold: "Readings outside thresholds",
  fall_like_event: "Fall-like events to review",
  unusual_change: "Unusual changes found",
  approval_requested: "Approvals you need to give",
  approval_decided: "Decisions on your requests",
  report_shared: "Reports shared with you",
  document_processed: "Document processing",
  system: "System messages",
};

function SeverityIcon({ n }: { n: NotificationRead }) {
  if (n.severity === "urgent") return <AlertTriangle className="size-4 shrink-0 text-danger" aria-label="Urgent" />;
  if (n.severity === "attention") return <Bell className="size-4 shrink-0 text-warn" aria-label="Needs attention" />;
  return <Info className="size-4 shrink-0 text-muted" aria-label="Information" />;
}

export function NotificationsView() {
  const qc = useQueryClient();
  const { status } = useLive();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["notifications", unreadOnly, page],
    queryFn: () => notificationService.list({ page, unreadOnly }),
    refetchInterval: status === "live" ? false : 60_000,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["notifications"] });
    void qc.invalidateQueries({ queryKey: ["notifications-unread"] });
  };
  const read = useMutation({ mutationFn: (n: NotificationRead) => (n.read_at ? notificationService.markUnread(n.id) : notificationService.markRead(n.id)), onSuccess: refresh });
  const all = useMutation({ mutationFn: notificationService.markAll, onSuccess: refresh });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;

  return (
    <>
      <PageHeader
        title="Notifications"
        description="Alerts about readings, fall-like events, unusual changes, approvals, shared reports and documents. They appear in the app only; nothing is sent by e-mail or text message, and they are not an emergency service."
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Panel
          title={q.data ? `${q.data.unread} unread` : "Notifications"}
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <div role="group" aria-label="Show" className="inline-flex rounded-md border border-line p-0.5 text-sm">
                {([false, true] as const).map((u) => (
                  <button key={String(u)} type="button" aria-pressed={unreadOnly === u} onClick={() => { setUnreadOnly(u); setPage(1); }}
                          className={cn("rounded px-2.5 py-1", unreadOnly === u ? "bg-surface font-medium" : "text-muted")}>
                    {u ? "Unread" : "All"}
                  </button>
                ))}
              </div>
              <Button size="sm" variant="secondary" loading={all.isPending} disabled={!q.data?.unread} onClick={() => all.mutate()}>
                <CheckCheck className="size-4" aria-hidden /> Mark all read
              </Button>
            </div>
          }
        >
          {q.isLoading && <Skeleton className="h-40" />}
          {q.data?.items.length === 0 && <EmptyState title={unreadOnly ? "No unread notifications" : "No notifications yet"} />}
          <ul className="divide-y divide-line" aria-label="Notifications">
            {q.data?.items.map((n) => (
              <li key={n.id} className={cn("flex gap-3 py-3", !n.read_at && "font-medium")}>
                <SeverityIcon n={n} />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2">
                    {n.link ? (
                      <Link href={n.link} onClick={() => !n.read_at && read.mutate(n)} className="text-trace hover:underline">{n.title}</Link>
                    ) : n.title}
                    {!n.read_at && <Badge tone="trace">New</Badge>}
                  </p>
                  {n.body && <p className="mt-0.5 text-sm font-normal text-muted">{n.body}</p>}
                  <p className="mt-1 text-xs font-normal text-muted">{KIND_LABEL[n.kind]} · {formatDateTime(n.updated_at)}</p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => read.mutate(n)} aria-label={n.read_at ? `Mark “${n.title}” unread` : `Mark “${n.title}” read`}>
                  {n.read_at ? "Mark unread" : "Mark read"}
                </Button>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <div className="mt-3 flex items-center gap-2 text-sm">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <span>Page {page} of {pages}</span>
              <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          )}
          <FormError message={read.error?.message ?? all.error?.message ?? null} />
        </Panel>
        <NotificationPreferencesPanel />
      </div>
    </>
  );
}

export function NotificationPreferencesPanel() {
  const q = useQuery({ queryKey: ["notification-preferences"], queryFn: notificationService.preferences });
  if (!q.data) return <Skeleton className="h-64" />;
  return <PreferencesForm initial={q.data} />;
}

/** Local state so checkboxes change at once; each change is saved, and reverted if saving fails. */
function PreferencesForm({ initial }: { initial: NotificationPreferences }) {
  const qc = useQueryClient();
  const [disabled, setDisabled] = useState<NotificationKind[]>(initial.disabled_kinds);
  const [live, setLive] = useState(initial.live_updates);
  const save = useMutation({
    mutationFn: (v: { disabled: NotificationKind[]; live: boolean; prev: { disabled: NotificationKind[]; live: boolean } }) =>
      notificationService.setPreferences(v.disabled, v.live),
    onError: (_e, v) => { setDisabled(v.prev.disabled); setLive(v.prev.live); },
    onSuccess: (p) => qc.setQueryData(["notification-preferences"], p),
  });
  const change = (nextDisabled: NotificationKind[], nextLive: boolean) => {
    const prev = { disabled, live };
    setDisabled(nextDisabled);
    setLive(nextLive);
    save.mutate({ disabled: nextDisabled, live: nextLive, prev });
  };
  const toggle = (k: NotificationKind) => change(disabled.includes(k) ? disabled.filter((x) => x !== k) : [...disabled, k], live);
  return (
    <Panel title="Notification settings" description="Choose what you are told about. Only in-app delivery exists.">
      <fieldset className="grid gap-2 text-sm">
        <legend className="sr-only">Notification kinds</legend>
        {initial.available_kinds.filter((k) => k !== "system").map((k) => (
          <label key={k} className="flex items-center gap-2">
            <input type="checkbox" className="accent-trace" checked={!disabled.includes(k)} onChange={() => toggle(k)} />
            {KIND_LABEL[k]}
          </label>
        ))}
      </fieldset>
      <label className="mt-4 flex items-start gap-2 border-t border-line pt-4 text-sm">
        <input type="checkbox" className="mt-1 accent-trace" checked={live} onChange={(e) => change(disabled, e.target.checked)} />
        <span>Live updates<span className="block text-muted">Pages refresh as new readings, notifications and workflow steps arrive.</span></span>
      </label>
      {disabled.includes("fall_like_event") && (
        <p className="mt-3 text-xs text-warn">Fall-like events still wait for review on the Fall-like events page even when this notification is off.</p>
      )}
      {save.isSuccess && !save.isPending && <p className="mt-3 text-xs text-muted" role="status">Saved.</p>}
      <FormError message={save.error?.message ?? null} />
    </Panel>
  );
}