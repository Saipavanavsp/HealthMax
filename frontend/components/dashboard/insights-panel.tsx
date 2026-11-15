"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CircleDashed } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { formatDate, formatDateTime } from "@/lib/utils";
import { mlService } from "@/services/ml";

/** Latest unusual-change analysis and fall-like events waiting for review (patient's own dashboard). */
export function InsightsPanel() {
  const { data } = useQuery({
    queryKey: ["dashboard-insights"],
    queryFn: async () => {
      const [runs, pending] = await Promise.all([mlService.anomalyHistory(null), mlService.fallEvents(null, "pending_review")]);
      return { run: runs.items[0] ?? null, pending: pending.total };
    },
  });
  return (
    <Panel title="Insights" description="Results from the analysis tools. Informational only.">
      {!data ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : (
        <ul className="grid gap-4 text-sm">
          <li className="flex items-start justify-between gap-3">
            <span className="flex items-start gap-2">
              {data.run && data.run.flagged_days > 0 ? <AlertTriangle className="mt-0.5 size-4 text-warn" aria-hidden /> : <CircleDashed className="mt-0.5 size-4 text-muted" aria-hidden />}
              <span>
                {data.run ? (
                  <>
                    <span className="font-medium">
                      {data.run.flagged_days} unusual {data.run.flagged_days === 1 ? "day" : "days"}
                    </span>{" "}
                    between {formatDate(data.run.analysis_start)} and {formatDate(data.run.analysis_end)}.
                    <span className="block text-muted">Analysed {formatDateTime(data.run.created_at)}.</span>
                  </>
                ) : (
                  "No unusual-change analysis has been run yet."
                )}
              </span>
            </span>
            <Button asChild variant="secondary" size="sm"><Link href="/anomalies">{data.run ? "View" : "Analyse"}</Link></Button>
          </li>
          <li className="flex items-start justify-between gap-3">
            <span className="flex items-start gap-2">
              {data.pending > 0 ? <AlertTriangle className="mt-0.5 size-4 text-warn" aria-hidden /> : <CircleDashed className="mt-0.5 size-4 text-muted" aria-hidden />}
              <span>
                <span className="font-medium">{data.pending} fall-like {data.pending === 1 ? "event" : "events"}</span> waiting for review.
              </span>
            </span>
            <Button asChild variant="secondary" size="sm"><Link href="/fall-detection">{data.pending ? "Review" : "Open"}</Link></Button>
          </li>
        </ul>
      )}
    </Panel>
  );
}
