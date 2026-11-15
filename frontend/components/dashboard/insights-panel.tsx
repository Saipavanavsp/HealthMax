"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CircleDashed, Sparkles } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge, Panel, Skeleton } from "@/components/ui/panel";
import { formatDate, formatDateTime } from "@/lib/utils";
import { mlService } from "@/services/ml";

/**
 * Latest unusual-change analysis and fall-like events waiting for review (patient's own dashboard).
 * These are model outputs, labelled as such; they are never presented as a diagnosis.
 */
export function InsightsPanel() {
  const { data } = useQuery({
    queryKey: ["dashboard-insights"],
    queryFn: async () => {
      const [runs, pending] = await Promise.all([mlService.anomalyHistory(null), mlService.fallEvents(null, "pending_review")]);
      return { run: runs.items[0] ?? null, pending: pending.total };
    },
  });
  return (
    <Panel
      title="AI insights"
      description="Results from the analysis tools. Informational only, not a diagnosis."
      actions={<Badge tone="trace"><Sparkles className="size-3" aria-hidden /> Model output</Badge>}
    >
      {!data ? (
        <div role="status"><span className="sr-only">Loading insights…</span><Skeleton className="h-28" /></div>
      ) : (
        <ul className="grid gap-3 text-sm">
          <li className="rounded-xl bg-surface p-4">
            <div className="flex items-start gap-3">
              {data.run && data.run.flagged_days > 0 ? <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden /> : <CircleDashed className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />}
              <div className="min-w-0 flex-1">
                <p className="text-xs text-muted">Unusual changes</p>
                {data.run ? (
                  <p className="mt-0.5">
                    <span className="font-medium">
                      {data.run.flagged_days} unusual {data.run.flagged_days === 1 ? "day" : "days"}
                    </span>{" "}
                    between {formatDate(data.run.analysis_start)} and {formatDate(data.run.analysis_end)}.
                    <span className="block text-xs text-muted">Analysed {formatDateTime(data.run.created_at)}.</span>
                  </p>
                ) : (
                  <p className="mt-0.5">No unusual-change analysis has been run yet.</p>
                )}
              </div>
              <Button asChild variant="secondary" size="sm"><Link href="/anomalies">{data.run ? "View" : "Analyse"}</Link></Button>
            </div>
          </li>
          <li className="rounded-xl bg-surface p-4">
            <div className="flex items-start gap-3">
              {data.pending > 0 ? <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden /> : <CircleDashed className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />}
              <div className="min-w-0 flex-1">
                <p className="text-xs text-muted">Fall-like events (unconfirmed)</p>
                <p className="mt-0.5">
                  <span className="font-medium">{data.pending} fall-like {data.pending === 1 ? "event" : "events"}</span> waiting for review.
                  <span className="block text-xs text-muted">A person must review each one; the detector is experimental.</span>
                </p>
              </div>
              <Button asChild variant="secondary" size="sm"><Link href="/fall-detection">{data.pending ? "Review" : "Open"}</Link></Button>
            </div>
          </li>
        </ul>
      )}
    </Panel>
  );
}
